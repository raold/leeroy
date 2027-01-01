"""The judge of the cases for a raise beside the owner (beside.py), by the rule written down before any run."""
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from leeroy_dojo.realm import beside
from leeroy_dojo.realm.layout import LayoutError

HEALER, SHAMAN, OTHERS = 31, 32, (33, 34, 35)
MET = 1000


def up(guid, ms, *, where=645, ghost=0, dist=2.5, above=0.1, hp=50, landed=645):
    return [f"dojo_beside up guid={guid} ms={ms} map={where} ghost={ghost}",
            f"dojo_beside stands guid={guid} ms={ms + 50} map={landed} dist={dist:.2f} above={above:.2f} hp={hp} mp=50"]


def raised(guid, ghost=0, there=1):
    return f"group_rez_beside_owner guid={guid} body_map=645 quiet_ms=60500 ghost={ghost} there={there}"


def struck(*guids, self_res=0):
    return [f"dojo_beside struck guid={guid} dead=1 self_res={self_res}" for guid in guids]


def last(ms, **where):
    return [f"dojo_beside last guid={guid[1:]} ms={ms} alive={alive} map={at}" for guid, (alive, at) in where.items()]


def met(ms=MET):
    return [f"dojo_beside met ms={ms}"]


LIVING = dict(g33=(1, 645), g34=(1, 645), g35=(1, 645))  # the watch names everybody at the end
HEALER_LAST = last(391000, g31=(1, 645), **LIVING)
GOOD = {
    "5": struck(HEALER) + [f"dojo_beside told guid={HEALER}"] + met() + [
        f"dojo_beside released guid={HEALER} ms=1500 map=0"] + last(721000, g31=(0, 0), **LIVING),
    "1a": struck(HEALER) + met() + [raised(HEALER)] + up(HEALER, MET + 61000) + HEALER_LAST,
    "1b": struck(HEALER) + met() + last(311000, g31=(0, 645), **LIVING),
    "2": ["dojo_beside fight on"] + struck(HEALER) + ["dojo_beside fight off ms=92000"] + met(93000) + [
        raised(HEALER)] + up(HEALER, 93000 + 60500) + last(483000, g31=(1, 645), **LIVING),
    "3": struck(SHAMAN, self_res=21169) + met() + up(SHAMAN, 20000, hp=20) + last(201000, g32=(1, 645), **LIVING),
    "4": struck(HEALER, *OTHERS, 99) + ["dojo_beside owner released map=0"] + [
        f"dojo_beside released guid={guid} ms=6000 map=0" for guid in (HEALER, *OTHERS)] + [
        "dojo_beside owner back map=645 hp=50"] + met(40000)
        + [line for i, guid in enumerate((HEALER, *OTHERS))
           for line in [raised(guid, ghost=1)] + up(guid, 40000 + 61000 + 1050 * i, where=0, ghost=1)]
        + last(351000, g31=(1, 645), **LIVING),
}


def status(**changed):
    return dict(kind="dojo-beside", format=1, state="done", failure="", cleanup=True, max_gap_ms=90) | changed


def asked(case, lines=None, **changed):
    got = beside.judge(case, status(**changed), GOOD[case] if lines is None else lines)
    return got["verdict"], got["why"]


@pytest.mark.parametrize("case", beside.CASES)
def test_each_case_passes_as_the_rule_says(case):
    assert asked(case) == ("passed", "")


def test_the_order_begins_with_the_release():
    assert beside.CASES == ("5", "1a", "1b", "2", "3", "4")


def swapped(case, old, new):
    lines = list(GOOD[case])
    at = [i for i, line in enumerate(lines) if old in line]
    assert at, old
    for i in at:
        lines[i:i + 1] = [lines[i].replace(old, new)]
    return lines


def without(case, word):
    lines = [line for line in GOOD[case] if word not in line]
    assert len(lines) < len(GOOD[case])
    return lines


def before(case, word, *more):
    lines = list(GOOD[case])
    at = next(i for i, line in enumerate(lines) if word in line)
    return lines[:at] + list(more) + lines[at:]


FAILS = {
    "told, and up in the dungeon": ("5", before("5", "last", *up(HEALER, 300000))),
    "told, raised outside, then it walked in": ("5", before("5", "last", *up(HEALER, 300000, where=0, landed=0),
                                                            f"dojo_beside moved guid={HEALER} ms=400000 map=645")),
    "told, and a raise though the switch is off": ("5", before("5", "last", raised(HEALER, 1))),
    "no raise at all": ("1a", struck(HEALER) + met() + last(391000, g31=(0, 645))),
    "a raise too late": ("1a", struck(HEALER) + met() + [raised(HEALER)] + up(HEALER, MET + 75001) + HEALER_LAST),
    "a raise too early": ("1a", struck(HEALER) + met() + [raised(HEALER)] + up(HEALER, MET + 59000) + HEALER_LAST),
    "a second raise": ("1a", before("1a", "last", raised(HEALER))),
    "a raise of another": ("1a", swapped("1a", "owner guid=31", "owner guid=33")),
    "up without a line": ("1a", without("1a", "group_rez_beside_owner")),
    "a line and nobody up": ("1a", struck(HEALER) + met() + [raised(HEALER)] + last(391000, g31=(0, 645))),
    "the teleport failed": ("1a", swapped("1a", "there=1", "there=0")),
    "too far away": ("1a", swapped("1a", "dist=2.50", "dist=10.01")),
    "a floor higher": ("1a", swapped("1a", "above=0.10", "above=3.01")),
    "a floor lower": ("1a", swapped("1a", "above=0.10", "above=-3.01")),
    "full health": ("1a", swapped("1a", "hp=50", "hp=100")),
    "almost no health": ("1a", swapped("1a", "hp=50", "hp=44")),
    "raised as a ghost that nobody released": ("1a", swapped("1a", "ghost=0", "ghost=1")),
    "dead again": ("1a", swapped("1a", "alive=1", "alive=0")),
    "off, and a raise": ("1b", before("1b", "last", raised(HEALER), *up(HEALER, MET + 61000))),
    "off, and up by itself": ("1b", before("1b", "last", *up(HEALER, MET + 61000))),
    "a raise in the fight": ("2", before("2", "fight off", raised(HEALER), *up(HEALER, 61000))),
    "a raise in the fight, and the clock broke later": (
        "2", before("2", "fight off", raised(HEALER), *up(HEALER, 61000)) + ["dojo_beside broken ms=95000"]),
    "a raise before the ankh's time was up": ("3", before("3", "up guid", raised(SHAMAN))),
    "one stays outside": ("4", swapped("4", "last guid=35 ms=351000 alive=1 map=645",
                                       "last guid=35 ms=351000 alive=1 map=0")),
    "one stays dead": ("4", swapped("4", "last guid=35 ms=351000 alive=1 map=645",
                                    "last guid=35 ms=351000 alive=0 map=0")),
    "two within one tick": ("4", swapped("4", "up guid=33 ms=102050", "up guid=33 ms=101000")),
    "two of them 0.8 s apart": ("4", swapped("4", "up guid=33 ms=102050", "up guid=33 ms=101800")),
    "only three lines": ("4", without("4", "group_rez_beside_owner guid=35")),
    "the first one too early": ("4", swapped("4", "met ms=40000", "met ms=42500")),
    "one of them not a ghost": ("4", swapped("4", "owner guid=34 body_map=645 quiet_ms=60500 ghost=1",
                                             "owner guid=34 body_map=645 quiet_ms=60500 ghost=0")),
}


@pytest.mark.parametrize("name", FAILS)
def test_fails(name):
    case, lines = FAILS[name]
    verdict, why = asked(case, lines)
    assert verdict == "FAILED" and why


UNKNOWN = {
    "nobody died": ("1a", swapped("1a", "dead=1", "dead=0")),
    "nobody was struck": ("1a", without("1a", "struck")),
    "never released": ("5", without("5", "released")),
    "the condition never came": ("1b", without("1b", "met")),
    "the condition broke": ("1a", before("1a", "group_rez", "dojo_beside broken ms=30000", "dojo_beside met ms=31000")),
    "the condition broke and stayed so": ("1b", before("1b", "last", "dojo_beside broken ms=200000")),
    "no end": ("1b", without("1b", "last")),
    "no fight": ("2", without("2", "fight on")),
    "the fight has no end": ("2", without("2", "fight off")),
    "no ankh ready": ("3", swapped("3", "self_res=21169", "self_res=0")),
    "the ankh didn't work, the limit did": (
        "3", struck(SHAMAN, self_res=21169) + met() + [raised(SHAMAN)] + up(SHAMAN, MET + 185000)
        + last(201000, g32=(1, 645))),
    "neither ankh nor line": ("3", struck(SHAMAN, self_res=21169) + met() + last(201000, g32=(0, 645))),
    "the owner never came back": ("4", without("4", "owner back")),
    "one bot was never released": ("4", without("4", "released guid=34")),
    "only four died": ("4", without("4", "struck guid=99")),
}


@pytest.mark.parametrize("name", UNKNOWN)
def test_unknown_is_never_passed(name):
    case, lines = UNKNOWN[name]
    verdict, why = asked(case, lines)
    assert verdict == "unknown" and why


@pytest.mark.parametrize("changed", [dict(state="watch"), dict(failure="beside_boss_missing"), dict(cleanup=False),
                                     dict(max_gap_ms=1001), dict(max_gap_ms=None), dict(kind="dojo-brc")])
@pytest.mark.parametrize("case", beside.CASES)
def test_a_broken_run_is_unknown(case, changed):
    assert asked(case, **changed)[0] == "unknown"


def test_a_line_that_is_cut_is_unknown():
    assert asked("1a", swapped("1a", " hp=50 mp=50", " hp="))[0] == "unknown"


# What no clock, no crash and no torn line can excuse, and what might: each of these with each of those is still a fail.
INEXCUSABLE = {
    "5: up in the dungeon": FAILS["told, and up in the dungeon"],
    "5: walked back in": FAILS["told, raised outside, then it walked in"],
    "5: a raise": FAILS["told, and a raise though the switch is off"],
    "5: alive there at the end, and no line says how": ("5", swapped("5", "last guid=31 ms=721000 alive=0 map=0",
                                                                     "last guid=31 ms=721000 alive=1 map=645")),
    "1b: a raise": ("1b", before("1b", "last", raised(HEALER))),
    "1b: up": FAILS["off, and up by itself"],
    "1b: alive at the end": ("1b", swapped("1b", "last guid=31 ms=311000 alive=0", "last guid=31 ms=311000 alive=1")),
    "1a: a second raise": FAILS["a second raise"],
    "2: a second raise": ("2", before("2", "last", raised(HEALER))),
    "2: a raise in the fight": FAILS["a raise in the fight"],
    "2: a raise in a fight that has no end": ("2", ["dojo_beside fight on"] + struck(HEALER) + [raised(HEALER)]),
    "4: two within one tick": FAILS["two within one tick"],
}
EXCUSES = {
    "a long tick": dict(status=dict(max_gap_ms=1001)), "no cleanup": dict(status=dict(cleanup=False)),
    "the cleanup failed": dict(status=dict(state="cleanup_failed", failure="bot_cleanup_failed")),
    "no status": dict(nothing=True), "the log breaks off": dict(whole=False),
    "a later line is torn": dict(more=["dojo_beside stands guid=34 ms=9"]),
    "the clock broke": dict(more=["dojo_beside broken ms=710000"]),
}


@pytest.mark.parametrize("excuse", EXCUSES)
@pytest.mark.parametrize("name", INEXCUSABLE)
def test_nothing_turns_such_a_fail_into_unknown(name, excuse):
    (case, lines), how = INEXCUSABLE[name], EXCUSES[excuse]
    said = {} if how.get("nothing") else status(**how.get("status", {}))
    assert beside.judge(case, said, lines + how.get("more", []), how.get("whole", True))["verdict"] == "FAILED"


@pytest.mark.parametrize("excuse", EXCUSES)
@pytest.mark.parametrize("name", ["a raise too late", "no raise at all", "too far away"])
def test_what_a_clock_or_a_crash_can_excuse_is_unknown(name, excuse):
    (case, lines), how = FAILS[name], EXCUSES[excuse]
    said = {} if how.get("nothing") else status(**how.get("status", {}))
    assert beside.judge(case, said, lines + how.get("more", []), how.get("whole", True))["verdict"] == "unknown"


@pytest.mark.parametrize("excuse", EXCUSES)
@pytest.mark.parametrize("case", beside.CASES)
def test_a_good_run_with_an_excuse_is_unknown(case, excuse):
    how = EXCUSES[excuse]
    said = {} if how.get("nothing") else status(**how.get("status", {}))
    assert beside.judge(case, said, GOOD[case] + how.get("more", []), how.get("whole", True))["verdict"] == "unknown"


TORN = {
    "a raise with the switch off, cut after its name": ("5", "group_rez_beside_owner guid=3", "FAILED"),
    "the same in 1b": ("1b", "group_rez_beside_owner guid=3", "FAILED"),
    "up in 1b, cut before the map": ("1b", "dojo_beside up guid=31 ms=62000 ma", "FAILED"),
    "up in 5, cut inside the map": ("5", "dojo_beside up guid=31 ms=62000 map=64", "unknown"),
    "up in 5, cut right after the map": ("5", "dojo_beside moved guid=31 ms=62000 map=645 ", "FAILED"),
    "up in 5, cut behind the map": ("5", "dojo_beside up guid=31 ms=62000 map=645 gho", "FAILED"),
    "up in 5, its last word the map": ("5", "dojo_beside up guid=31 ms=62000 map=645", "FAILED"),
    "up outside, and another's line in it": (
        "5", "dojo_beside up guid=31 ms=62dojo_beside last guid=34 ms=9 alive=1 map=645", "unknown"),
    "a number with another line in it": ("4", "dojo_beside up guid=34 ms=62dojo_beside", "unknown"),
    "nobody's number": ("5", "dojo_beside last guid=x1 ms=9 alive=1 map=645", "unknown"),
    "nobody was struck": ("5", "dojo_beside struck guid=x1 dead=1 self_res=0", "unknown"),
    "a raise, cut to its name": ("1b", "group_rez_beside_owner", "FAILED"),
    "two lines in one": ("5", "dojo_beside up guid=31 ms=62dojo_beside stands guid=31 ms=62050", "unknown"),
    "half a name": ("5", "dojo_beside u", "unknown"),
}


@pytest.mark.parametrize("name", TORN)
def test_a_torn_line_counts_as_far_as_it_can_be_read(name):
    case, line, verdict = TORN[name]
    assert asked(case, before(case, "last", line))[0] == verdict


def test_who_died_is_known_without_the_struck_line():
    alive = swapped("5", "last guid=31 ms=721000 alive=0 map=0", "last guid=31 ms=721000 alive=1 map=645")
    torn = ["dojo_beside struck gu" if "struck" in line else line for line in alive]
    assert asked("5", torn)[0] == "FAILED"
    assert asked("5", [line for line in torn if "released" not in line])[0] == "FAILED"  # it was told to release
    assert asked("5", [line for line in torn if "told" not in line])[0] == "FAILED"  # it released


def test_one_who_never_died_is_alive_in_the_dungeon_and_that_is_no_fail():
    lines = [line.replace("dead=1", "dead=0") for line in GOOD["5"] if "released" not in line]
    lines = [line.replace("last guid=31 ms=721000 alive=0 map=0", "last guid=31 ms=721000 alive=1 map=645")
             for line in lines]
    assert asked("5", lines)[0] == "unknown"


def test_a_raise_after_the_fight_is_none_in_it_though_the_fights_end_is_torn():
    assert asked("2", swapped("2", "fight off ms=92000", "fight off ms="))[0] == "unknown"


def test_the_gaps_between_the_four_raises_are_told():
    got = beside.judge("4", status(), GOOD["4"])
    assert got["gaps_ms"] == [1050, 1050, 1050]
    told = beside.line_of(dict(case="4", number=1) | got)
    assert told == "4.1: passed (as written); raises 1050, 1050, 1050 ms apart"
    close = [line.replace("ms=102050", "ms=101950") for line in GOOD["4"]]
    got = beside.judge("4", status(), close)
    assert got["verdict"] == "passed" and got["gaps_ms"] == [950, 1150, 1050]
    assert beside.line_of(dict(case="4", number=2) | got).endswith("raises 950, 1150, 1050 ms apart, LOOK: under 1.0 s")
    got = beside.judge("4", status(max_gap_ms=1001), close)
    assert got["verdict"] == "unknown" and got["gaps_ms"] == [950, 1150, 1050]
    got = beside.judge("1a", status(), GOOD["1a"])
    assert "gaps_ms" not in got and beside.line_of(dict(case="1a", number=2) | got) == "1a.2: passed (as written)"


def test_only_this_runs_lines_are_read():
    log = ["x group_rez_beside_owner guid=1", "t dojo_beside start token=old case=off", "t dojo_beside done token=old",
           "12:00 [INFO] dojo_beside start token=new case=off", "12:01 dojo_beside met ms=5", "12:02 other",
           "12:03 [x] group_rez_blocked reason=no_caster", "12:04 group_rez_beside_owner guid=7 body_map=645",
           "12:05 dojo_beside done token=new", "12:06 group_rez_beside_owner guid=8"]
    mine = ["dojo_beside met ms=5", "group_rez_beside_owner guid=7 body_map=645"]
    assert beside.own_lines(log, "new") == (mine, True)
    assert beside.own_lines(log[:-2], "new") == (mine, False)  # it breaks off: what was said before it still counts
    assert beside.own_lines(log[:-2] + ["12:05 dojo_beside done token=ne", log[-1]], "new") == (mine, False)
    assert beside.own_lines(log, "other") == (None, False)
    for cut in ("group_rez_beside_owner", "group_rez_beside_ow", "group_rez_be", "dojo_beside"):  # never dropped unseen
        assert beside.own_lines(log[:-2] + [f"12:05 {cut}", log[-2]], "new") == ([*mine, cut], True)
    two = "12:05 dojo_beside met ms=612:05 dojo_beside up guid=31 ms=7 map=645 ghost=0"  # run into each other
    assert beside.own_lines(log[:-2] + [two, log[-2]], "new") == (
        [*mine, "dojo_beside met ms=612:05", "dojo_beside up guid=31 ms=7 map=645 ghost=0"], True)


def played(answers):
    """The plan's runs with these verdicts, in order: what was played, and the whole answer."""
    told = iter(answers)
    runs = []

    def play(case, number):
        runs.append(f"{case}.{number}")
        return dict(case=case, number=number, verdict=next(told), why="")

    return runs, beside.play_all(beside.CASES, play)


def test_every_case_is_played_twice_in_order():
    runs, answer = played(["passed"] * 12)
    assert runs == ["5.1", "5.2", "1a.1", "1a.2", "1b.1", "1b.2", "2.1", "2.2", "3.1", "3.2", "4.1", "4.2"]
    assert answer["ok"] and not answer["stopped"]


def test_a_fail_of_case_5_ends_it_all():
    runs, answer = played(["FAILED"])
    assert runs == ["5.1"] and not answer["ok"] and "PM" in answer["stopped"]


def test_a_fail_elsewhere_counts_and_the_others_are_still_played():
    runs, answer = played(["passed"] * 2 + ["FAILED"] + ["passed"] * 9)
    assert len(runs) == 12 and not answer["ok"] and not answer["stopped"]


def test_an_unknown_is_played_once_more_and_then_goes_to_the_pm():
    runs, answer = played(["unknown"] + ["passed"] * 12)
    assert runs[:3] == ["5.1", "5.2", "5.3"] and answer["ok"]
    runs, answer = played(["passed"] * 2 + ["unknown", "passed", "unknown"] + ["passed"] * 8)
    assert runs[2:6] == ["1a.1", "1a.2", "1a.3", "1b.1"]
    assert not answer["ok"] and not answer["stopped"]


def test_a_case_5_that_stays_unknown_ends_it_all():
    runs, answer = played(["unknown", "unknown"])
    assert runs == ["5.1", "5.2"] and not answer["ok"] and "PM" in answer["stopped"]


CONF = {"Leeroy.Enable": "0", "Leeroy.GuildId": "0", "Leeroy.HumanGuid": "0", "Leeroy.Bridge.Host": "127.0.0.1",
        "Leeroy.Bridge.Port": "17878", "Leeroy.GroupRez.Enable": "1", "Leeroy.GroupRez.ReleaseSeconds": "60",
        "Leeroy.GroupRez.RaiseBesideOwner": "1"}


def configured(tmp_path, **changed):
    conf = tmp_path / "modules" / "mod_leeroy.conf"
    conf.parent.mkdir(exist_ok=True)
    rows = CONF | {f"Leeroy.{key.replace('_', '.')}": value for key, value in changed.items()}
    conf.write_text("".join(f"{key} = {value}\n" for key, value in rows.items() if value is not None))
    return conf


@pytest.mark.parametrize("changed,says", [
    (dict(GroupRez_RaiseBesideOwner=None), "RaiseBesideOwner"), (dict(Enable="1"), "Leeroy.Enable"),
    (dict(Bridge_Port="7878"), "bridge"), (dict(Bridge_Host="0.0.0.0"), "bridge"), (dict(Bridge_Port=None), "bridge")])
def test_a_realm_that_cannot_play_them_is_refused(tmp_path, changed, says):
    configured(tmp_path, **changed)
    with pytest.raises(LayoutError, match=says):
        beside.settings_before(tmp_path, 17878)


def test_the_settings_as_they_were(tmp_path):
    configured(tmp_path)
    assert beside.settings_before(tmp_path, 17878) == {
        key: CONF[key] for key in CONF if not key.startswith("Leeroy.Bridge")}


LATE = {"crash": OSError("the world is gone"), "ctrl-c": KeyboardInterrupt(), "unforeseen": RuntimeError("what?")}


@pytest.fixture
def realm(tmp_path, monkeypatch):
    """A made-up realm: its driver answers from the case's good lines. `realm.breaks` makes a step of it fail."""
    conf, played = configured(tmp_path), []
    (tmp_path / "logs").mkdir()
    (tmp_path / "build").mkdir()
    (tmp_path / "build" / "dojo-configure.json").write_text('{"offline_acceptance": true}')
    layout = SimpleNamespace(configs=tmp_path, data=tmp_path, logs=tmp_path / "logs", ports=dict(leeroy=17878),
                             roots=dict(build=tmp_path / "build"), server=SimpleNamespace(root_cnf=None))
    made = SimpleNamespace(layout=layout, conf=conf, played=played, breaks=None, up=False, evidence=None)

    class Client:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

        def command(self, said):
            if made.breaks == "driver":
                raise OSError("the line is dead")
            if said == "dojo beside status" and made.breaks in LATE:
                raise LATE[made.breaks]
            if said.startswith("dojo beside start"):
                word, token = said.split()[3:]
                case = next(case for case, its in beside.WORDS.items() if its == word)
                played.append((case, conf.read_text()))
                lines = [f"dojo_beside start token={token} case={word}", *GOOD[case], f"dojo_beside done token={token}"]
                if made.evidence:
                    lines[-1:] = made.evidence  # and then it breaks off
                (layout.logs / "Server.log").write_text("\n".join(lines) + "\n")
                return "dojo beside: started"
            return "dojo-beside " + json.dumps(status())

    def start(*_, **__):
        made.up = True
        if made.breaks == "start":
            raise beside.world.WorldError("it doesn't start")

    monkeypatch.setattr(beside.world, "running", lambda _: made.up)
    monkeypatch.setattr(beside.world, "start", start)
    monkeypatch.setattr(beside.world, "stop", lambda *_, **__: setattr(made, "up", False))
    monkeypatch.setattr(beside.world, "preflight", lambda _: {})
    monkeypatch.setattr(beside.world, "ra", lambda _: Client())
    monkeypatch.setattr(beside.mysql, "Client", lambda *_: None)
    monkeypatch.setattr(beside.mysql, "verify_identity", lambda *_: None)
    monkeypatch.setattr(beside.raids, "provenance", lambda _: {})
    monkeypatch.setattr(beside.offline, "_fixture_accounts", lambda *_: None)
    monkeypatch.setattr(beside.offline, "prepare_fixture", lambda *_: (dict(guild=4, owner=9), "digest"))
    return made


def test_a_whole_run(realm):
    before, on_disk = realm.conf.read_text(), []

    def log(_):  # said after every run: the report has it by then, should the command be killed
        on_disk.append(len(json.loads(next(realm.layout.data.glob("runs/*/report.json")).read_text())["runs"]))

    report = beside.run(realm.layout, log=log)
    assert on_disk == list(range(1, 13))
    assert report["ok"] and [case for case, _ in realm.played] == [case for case in beside.CASES for _ in range(2)]
    for case, conf in realm.played:
        assert "Leeroy.Enable = 1\n" in conf and "Leeroy.HumanGuid = 9\n" in conf
        assert f"RaiseBesideOwner = {0 if case in ('5', '1b') else 1}\n" in conf
    assert realm.conf.read_text() == before and not realm.up
    kept = json.loads((Path(report["out"]) / "report.json").read_text())
    assert kept["ok"] and len(kept["runs"]) == 12 and (Path(report["out"]) / "4-2" / "Server.log").is_file()


@pytest.mark.parametrize("breaks", ["driver", "start"])
def test_whatever_fails_the_world_is_down_and_the_settings_are_back(realm, breaks):
    before, realm.breaks = realm.conf.read_text(), breaks
    report = beside.run(realm.layout, log=lambda _: None)
    assert not report["ok"] and [run["verdict"] for run in report["runs"]] == ["unknown"] * 2 and report["stopped"]
    assert realm.conf.read_text() == before and not realm.up


def test_a_fail_before_a_crash_counts(realm):
    realm.breaks, realm.evidence = "crash", up(HEALER, 300000)
    report = beside.run(realm.layout, log=lambda _: None)
    assert [run["verdict"] for run in report["runs"]] == ["FAILED"] and report["stopped"] and not report["ok"]


def test_a_crash_without_a_fail_is_unknown_and_says_why(realm):
    realm.breaks = "crash"
    run = beside.run(realm.layout, ["1b"], log=lambda _: None)["runs"][0]
    assert run["verdict"] == "unknown" and "the world is gone" in run["why"]


@pytest.mark.parametrize("breaks", ["ctrl-c", "unforeseen"])
def test_what_was_played_is_kept_whatever_ends_it(realm, breaks):
    before, told, playing = realm.conf.read_text(), [], len(realm.played)

    def log(said):
        told.append(said)
        if sum(line.startswith("case ") for line in told) == 2:
            realm.breaks, realm.evidence = breaks, [raised(HEALER), *up(HEALER, 62000), raised(HEALER)]

    with pytest.raises((KeyboardInterrupt, RuntimeError)):
        beside.run(realm.layout, log=log)
    kept = json.loads(next(realm.layout.data.glob("runs/*/report.json")).read_text())
    seen = [(run["case"], run["verdict"]) for run in kept["runs"]]
    assert seen == [("5", "passed"), ("5", "passed"), ("1a", "FAILED")]
    assert not kept["ok"] and realm.conf.read_text() == before and not realm.up and playing == 0
    assert any("FAILED" in line for line in told)


def test_an_old_log_is_not_this_runs(realm):
    realm.breaks = "start"
    (realm.layout.logs / "Server.log").write_text("dojo_beside start token=old case=told\ndojo_beside done token=old\n")
    assert beside.run(realm.layout, ["1a"], log=lambda _: None)["runs"][0]["lines"] is None


def test_a_build_without_the_fixtures_is_refused(realm):
    (realm.layout.roots["build"] / "dojo-configure.json").write_text("{}")
    with pytest.raises(LayoutError, match="OfflineAcceptance"):
        beside.run(realm.layout, log=lambda _: None)


def test_the_switch_of_each_case():
    fixture = dict(guild=4, owner=9)
    for case in beside.CASES:
        want = beside.settings_for(case, fixture)
        assert want["Leeroy.GroupRez.RaiseBesideOwner"] == ("0" if case in ("5", "1b") else "1")
        assert (want["Leeroy.Enable"], want["Leeroy.GuildId"], want["Leeroy.HumanGuid"]) == ("1", "4", "9")
        assert (want["Leeroy.GroupRez.Enable"], want["Leeroy.GroupRez.ReleaseSeconds"]) == ("1", "60")


def test_the_status_is_one_line_of_json():
    said = "x\ndojo-beside " + json.dumps(status()) + "\n"
    assert beside.parse_status(said)["state"] == "done"
    with pytest.raises(ValueError):
        beside.parse_status("nothing")
