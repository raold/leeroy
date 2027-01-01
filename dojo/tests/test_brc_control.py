"""`realm brc-control`: a world with two settings off in which three counters rise on purpose, what proves that a try ran
so, and what `realm sets --judge --shown-by` takes from such a folder or from one of the rounds."""

import argparse
import contextlib
import io
import json
import re
import unittest
from pathlib import Path
from unittest.mock import patch

import test_brc_diag as diag
import test_brc_judge as judged
from instance_lines import PULLED, opened
from leeroy_dojo.realm import brc, brc_control, brc_diag, brc_live, brc_rounds, cli, raids, sets, world
from leeroy_dojo.realm.layout import LayoutError
from test_brc_diag import made
from test_realm import running_worlds

STRATEGIES, PASS = "Playerbots.ApplyInstanceStrategies", "DungeonClear.SteepPass"
OFF = {STRATEGIES: 0, PASS: 0}
TOKENS = {"zealots": "brc-corla", "stall": "brc-karsh", "skull": "brc"}
FIRST = [("brc-corla", 91), ("brc-karsh", 94), ("brc", 97)]
RISES = {91: dict(zealots_evolved=2, zealot_unbeamed_s_max=44), 94: dict(stall_samples=110), 97: dict(skull_hits=4)}
REVISIONS = dict(source="a" * 40, core="b" * 40, playerbots="c" * 40, dungeonclear="d" * 40)
BUILD = dict(revisions=REVISIONS, judge="a" * 40, worldserver_sha256="e" * 64, layout_sha256="f" * 64,
             configs={"worldserver.conf": "1"})


def mech(**counts):
    return made(diag.MECH + " raz_near_samples=0 stall_samples=0", **{**dict(
        skull_hits=0, zealots_evolved=0, zealot_unbeamed_s_max=0, mind_controlled=0, flicker_max_10s=0, beam_plans=5,
        karsh_plans=2), **counts})


class Realm(diag.FakeRealm):
    """The diagnosis' realm: `off` holds the settings that this world was started without, or a value that didn't reach
    it. `counts` and `says`, by seed: what a run's mech line holds, and what becomes of a line of its logs."""

    def __init__(self, test):
        super().__init__(test)
        self.off, self.unheard, self.counts, self.says = set(), set(), dict(RISES), {}
        self.plays.update({("brc-corla", seed): "wipe" for seed in (91, 92, 93)})
        self.plays.update({("brc-karsh", seed): "stall" for seed in (94, 95, 96)})

    def written(self, line):
        seed = next((p["seed"] for p in reversed(self.plans.values())), None)
        off = self.off - self.unheard
        if line.endswith(diag.OPENED) and PASS in off:
            return []
        if line.startswith("dojo_brc_romogg") and STRATEGIES in off:
            line = made(line, chain_bots=0, run_bots=0, stuck_bots=0)
        if line.startswith("dojo_brc_mech"):
            plans = dict(beam_plans=0, karsh_plans=0) if STRATEGIES in off else {}
            line = made(mech(**{**plans, **self.counts.get(seed, {})}), instance=re.search(r"instance=(\d+)", line)[1])
        return self.says[seed](line) if seed in self.says else [line]


Base = type("Base", (unittest.TestCase,), {name: member for name, member in vars(diag.SessionTest).items()
                                           if not name.startswith(("test_", "__"))})


class Played(Base):
    def setUp(self):
        super().setUp()
        self.realm = Realm(self)
        self.clock.on_sleep = self.realm.tick
        self.source, self.given = dict(BUILD), []

    def log(self, name, *lines):
        super().log(name, *(said for line in lines for said in self.realm.written(line)))

    def start(self, layout, log=print, settings=None):
        self.given.append(dict(settings or {}))
        self.realm.off = {name for name, value in self.given[-1].items() if value == 0}
        newest = max((self.root / "data/runs").glob("*/state.json"), key=lambda path: path.stat().st_mtime_ns)
        self.before_the_start = json.loads(newest.read_text(encoding="utf-8"))["sessions"][-1].get("settings")
        super().start(layout, log)

    def keep_logs(self, layout, out, started_at):
        super().keep_logs(layout, out, started_at)
        return {name: raids.fingerprint(Path(out) / name) for name in ("Server.log", "DungeonClear.log")}

    def play(self, **kw):
        try:
            report = brc_control.run(self.layout, log=lambda _: None, **kw)
        except LayoutError as error:
            self.fail(str(error))
        self.assertIn("controls", report)
        return report

    def refused(self, words, error=LayoutError, **kw):
        starts, sent = self.starts, len(self.realm.sent)
        with self.assertRaisesRegex(error, words):
            brc_control.run(self.layout, log=lambda _: None, **kw)
        self.assertEqual((self.starts, len(self.realm.sent)), (starts, sent))

    def control(self, report, name):
        return next((c for c in report["controls"] if c["control"] == name), dict(shown=None, to_the_pm=None, tries=[]))

    def shown(self, report):
        return {c["control"]: c["shown"] and (c["shown"]["seed"], c["shown"]["value"]) for c in report["controls"]}

    def why(self, report, name, seed):
        return "; ".join(next((t["why"] for t in self.control(report, name)["tries"] if t["seed"] == seed), ["no try"]))

    def state_of(self, report):
        return json.loads((Path(report["out"]) / "state.json").read_text(encoding="utf-8"))

    @contextlib.contextmanager
    def case(self, *case):
        """A realm of its own for each case."""
        with self.subTest(case=case):
            self.setUp()
            try:
                yield
            finally:
                self.doCleanups()


ALL_SHOWN = {"zealots": (91, 2), "stall": (94, 110), "skull": (97, 4)}


class SessionTest(Played):
    def test_one_call_plays_the_three_tries_in_one_world_with_the_two_settings_off(self):
        report = self.play()
        self.assertEqual((self.ran(), self.given, self.starts), (FIRST, [OFF], 1))
        self.assertEqual((self.shown(report), report["left"], report["finished"]), (ALL_SHOWN, [], True))
        self.assertEqual(brc_control.not_shown(report), [])
        starts = [text for text in self.realm.sent if text.startswith(".dc test plan start ")]
        self.assertEqual({re.sub(r"start \S+|seed=\d+", "", text) for text in starts},
                         {".dc test plan  total=1 concurrent=1 level=82 ilvl=245 quality=epic "})
        stopped = {text.split()[-1] for text in self.realm.sent if text.startswith(".dc test plan stop ")}
        self.assertEqual(stopped, {plan for plan, p in self.realm.plans.items() if p["token"] == "brc"})

    def test_the_record_says_what_its_world_was_started_with_before_it_is(self):
        report = self.play()
        self.assertEqual(self.before_the_start, OFF)
        self.assertEqual([s.get("settings") for s in self.state_of(report)["sessions"]], [OFF])
        self.assertEqual((brc_control.SETTINGS, set(OFF) - set(world.FROM_ENV)), (OFF, set()))
        self.assertTrue(set(world.child_env(brc_control.SETTINGS).items()) >= {
            ("AC_PLAYERBOTS_APPLY_INSTANCE_STRATEGIES", "0"), ("AC_DUNGEON_CLEAR_STEEP_PASS", "0")})

    def test_the_report_says_what_these_runs_are_and_what_was_off(self):
        text = brc_control.text(self.play())
        self.assertRegex(text.splitlines()[0], r"^Shown to count on this build: 3 of 3\. .*No win, no loss, no seed of a "
                                               r"round or a set, and no bar reads them")
        self.assertIn(f"started with {STRATEGIES} = 0, {PASS} = 0. No round, set, stimulus or reading runs so.", text)
        self.assertRegex(text, r"(?m)^zealots_evolved \(Corla, brc-corla, seeds 91, 92, 93\): shown, 2 in seed 91$")
        self.assertNotRegex(text, r"\d wins|\d losses|\d kills")
        self.assertIn("Control runs", (Path(self.play_again()["out"]) / "control-report.json").read_text(
            encoding="utf-8").splitlines()[0])

    def play_again(self):
        """The report again, from the folder alone."""
        [out] = (self.root / "data/runs").iterdir()
        return brc_control.reread(out)

    def test_its_seeds_are_used_by_nothing_else(self):
        mine = [seed for part in brc_control.CONTROLS for seed in part.seeds]
        self.assertEqual(mine, list(range(91, 100)))
        others = {seed for plan in brc_rounds.PLANS.values() for part in plan for seed in part.seeds}
        others |= {seed for reading in brc_live.READINGS.values() for seed in reading.seeds}
        others |= {seed for spec in sets.BRC.specs for seed in spec.seeds()} | set(range(1, brc_diag.FIRST_SEEDS + 20))
        self.assertEqual(others & set(mine), set())

    def test_a_try_that_shows_nothing_is_repeated_with_the_next_seed_three_times_at_most(self):
        for name, counter, seeds in (("zealots", "zealots_evolved", (91, 92, 93)), ("stall", "stall_samples", (94, 95, 96)),
                                     ("skull", "skull_hits", (97, 98, 99))):
            for rises in (1, 2, None):
                with self.case(name, rises):
                    self.realm.counts |= {seed: {counter: 0} for seed in seeds}
                    if rises is not None:
                        self.realm.counts[seeds[rises]] = {counter: 3}
                    report = self.play()
                    played = seeds[:rises + 1] if rises is not None else seeds
                    self.assertEqual([seed for token, seed in self.ran() if token == TOKENS[name]], list(played))
                    self.assertEqual(self.shown(report), ALL_SHOWN | {name: (seeds[rises], 3) if rises else None})
                    self.assertEqual((self.control(report, name)["to_the_pm"], report["left"], self.starts),
                                     (rises is None, [], 1))
                    self.assertEqual(brc_control.not_shown(report), [name] if rises is None else [])
                    if rises is None:
                        self.assertRegex(brc_control.text(report), rf"(?m)^{counter} .*: shown by none of its three seeds, "
                                                                   "to the PM$")

    # The proof that the settings were off

    def nothing(self, name, seed, says=None, why="", **counts):
        """A try whose logs prove too little: its counter is above 0, and it shows nothing."""
        self.realm.counts[seed] = RISES[seed] | counts
        if says:
            self.realm.says[seed] = says
        report = self.play()
        self.assertRegex(self.why(report, name, seed), why)
        self.assertNotEqual((self.control(report, name)["shown"] or dict(seed=None))["seed"], seed)
        self.assertIn((TOKENS[name], seed + 1), self.ran())
        return report

    def test_a_plan_at_the_beams_or_at_karsh_shows_that_the_strategies_were_on(self):
        for name, seed in (("zealots", 91), ("stall", 94), ("skull", 97)):
            for plans in ("beam_plans", "karsh_plans"):
                for value in (1, "na"):
                    with self.case(name, plans, value):
                        self.nothing(name, seed, why=f"^{plans} reads {value}$", **{plans: value})

    def test_a_mech_line_that_is_missing_doubled_cut_or_damaged_shows_nothing(self):
        def of(change):
            return lambda line: change(line) if line.startswith("dojo_brc_mech") else [line]
        for why, change in (("dojo_brc_mech: missing", lambda line: []), ("dojo_brc_mech: twice", lambda line: [line] * 2),
                            ("dojo_brc_mech: no karsh_plans", lambda line: [line[:line.index(" karsh_plans")]]),
                            ("dojo_brc_mech: bad beam_plans", lambda line: [made(line, beam_plans="")]),
                            ("dojo_brc_mech: bad beam_plans", lambda line: [made(line, beam_plans="none")]),
                            ("dojo_brc_mech: a field twice", lambda line: [line + " beam_plans=0"]),
                            ("glued to other text", lambda line: ["0.0 yd " + line]),
                            ("glued to other text", lambda line: [line + " and more"])):
            for name, seed in (("zealots", 91), ("skull", 97)):
                with self.case(name, why):
                    self.nothing(name, seed, of(change), why)

    def test_a_counter_that_its_line_lacks_or_cannot_say_shows_nothing(self):
        for change in (lambda line: line[:line.index(" stall_samples")], lambda line: made(line, stall_samples="na"),
                       lambda line: made(line, stall_samples="x")):
            with self.case(change("x stall_samples=1")):
                self.nothing("stall", 94, lambda line: [change(line)] if line.startswith("dojo_brc_mech") else [line],
                             "its mech line has no stall_samples")

    def test_any_word_of_the_steep_pass_in_that_world_shows_nothing(self):
        """PM: no line that it opened. Its failures tell that it was on too, and so does what is left of a cut line."""
        for file, line in (("DungeonClear.log", diag.OPENED), ("DungeonClear.log", "[DC] steep"),
                           *(("Server.log", shut) for shut in diag.SHUT)):
            with self.case(file, line):
                stamp = "2099-01-01 00:00:00 " if file == "DungeonClear.log" else ""
                begun = self.realm.boot

                def boot():
                    begun()
                    self.realm.launch_line = stamp + line
                self.realm.boot = boot
                started = self.realm.launch

                def launch(plan, p):
                    super(Played, self).log(file, *filter(None, [self.realm.__dict__.pop("launch_line", None)]))
                    started(plan, p)
                self.realm.launch = launch
                report = self.play()
                self.assertEqual((self.shown(report), len(self.ran())), (dict.fromkeys(TOKENS), 9))
                self.assertRegex(self.why(report, "stall", 94), "its world's logs tell of the steep pass")

    def test_a_setting_that_did_not_reach_the_world_shows_nothing(self):
        for lost in (STRATEGIES, PASS):
            with self.case(lost):
                self.realm.unheard = {lost}
                self.assertEqual(self.shown(self.play()), dict.fromkeys(TOKENS))

    def test_the_steep_pass_of_an_earlier_world_in_the_same_log_says_nothing(self):
        early = self.clock.strftime("%Y-%m-%d %H:%M:%S", self.clock.localtime(self.clock.now - 60))
        (self.logs / "DungeonClear.log").write_text(f"{early} {diag.OPENED}\n", encoding="utf-8")
        self.assertEqual(self.shown(self.play()), ALL_SHOWN)

    def test_a_word_of_it_without_a_time_may_be_this_world_s(self):
        early = self.clock.strftime("%Y-%m-%d %H:%M:%S", self.clock.localtime(self.clock.now - 60))
        (self.logs / "DungeonClear.log").write_text(f"{early} [DC] x\n{diag.OPENED}\n", encoding="utf-8")
        self.assertEqual(self.shown(self.play()), dict.fromkeys(TOKENS))

    def test_a_dungeon_clear_log_that_does_not_hold_the_whole_run_shows_nothing(self):
        for gone in ("TESTPLAN tp-1 launched", "TESTRUN tr-tp-1 running", "TESTRUN END tr-tp-1 "):
            with self.case(gone):
                self.nothing("zealots", 91, lambda line: [] if gone in line else [line],
                             "DungeonClear.log doesn't hold it from its start to its end")
        with self.case("another run's end"):
            self.nothing("zealots", 91, lambda line: [line.replace("TESTRUN END tr-tp-1 ", "TESTRUN END tr-tp-10 ")],
                         "DungeonClear.log doesn't hold it from its start to its end")

    def test_rom_ogg_s_own_line_has_to_show_that_no_bot_was_told_a_plan(self):
        """The mech line counts no plan of his, so a 0 there says nothing in a run that ends with him."""
        def of(change):
            return lambda line: change(line) if line.startswith("dojo_brc_romogg") else [line]
        for why, change in (("no whole dojo_brc_romogg line", lambda line: []),
                            ("no whole dojo_brc_romogg line", lambda line: [line[:-14]]),
                            ("no whole dojo_brc_romogg line", lambda line: ["hp=9 " + line]),
                            ("^run_bots reads 2$", lambda line: [line, made(line, pull=2, run_bots=2)]),
                            *((f"^{name} reads {value}$", lambda line, name=name, value=value: [made(line, **{name: value})])
                              for name in ("chain_bots", "run_bots", "stuck_bots") for value in (1, "na"))):
            with self.case(why):
                self.nothing("skull", 97, of(change), why)

    # A damaged line beside a whole one (Codex on #897): it may say what the whole one doesn't

    def beside(self, tag, name, seed, *damages, why="can't be read"):
        """Each damage in a line of its own, before and after the whole one that has `tag` in it."""
        for n, damage in enumerate(damages):
            for before in (True, False):
                with self.case(tag, name, n, before):
                    self.nothing(name, seed, lambda line: [line] if tag not in line else
                                 [damage(line), line] if before else [line, damage(line)], why)

    def test_a_damaged_line_of_rom_ogg_s_beside_a_whole_one_shows_nothing(self):
        def bots(line):
            return made(line, run_bots=3)
        self.beside("dojo_brc_romogg", "skull", 97, lambda line: bots(line)[:bots(line).index(" stuck_bots")],
                    lambda line: made(line, run_bots="3x"), lambda line: bots(line) + " run_bots=3",
                    lambda line: line[:len("dojo_brc_rom")], lambda line: "hp=9 " + bots(line), lambda line: "x" + bots(line),
                    lambda line: bots(line) + " and more", lambda line: re.sub(r" instance=\d+", "", bots(line)),
                    lambda line: "dojo_brc_romogg instance=", lambda line: bots(line)[line.index("un_bots"):],
                    lambda line: bots(line)[line.index(" stuck_bots") - 1:],
                    lambda line: made(bots(line), instance=999))

    def test_a_damaged_mech_line_beside_a_whole_one_shows_nothing(self):
        for name, seed in (("zealots", 91), ("stall", 94), ("skull", 97)):
            self.beside("dojo_brc_mech", name, seed, lambda line: made(line, beam_plans=3)[:line.index(" karsh_plans")],
                        lambda line: re.sub(r" instance=\d+", "", made(line, beam_plans=3)), lambda line: "x" + line,
                        lambda line: "dojo_brc_me", lambda line: "dojo_brc_mech instance=", why="can't be read|dojo_brc_mech: ")

    def test_a_damaged_line_of_a_start_a_fight_or_its_end_shows_nothing(self):
        """The judge's own look at a log (gates.torn), with the fields that the rounds ask of each line."""
        self.beside("dojo_brc_stage", "zealots", 91, lambda line: line[:line.index(" from")])
        self.beside("dojo_brc_end", "zealots", 91, lambda line: line[:line.index(" result")])
        for line in ("brc_encounter instance=1 boss=cor", "brc_encounter instance=1 boss=corla event=eng", "dojo_brc_",
                     "dojo_brc_end instance=1 pull=1 boss=corla", "dojo_brc_fight instance=1 boss=corla pull=1 result=wi",
                     "0.0dojo_brc_beam instance=1 pull=1 member=2 post=1 stacks=3 left_ms=1 back_ms=2 ended=back died=0 feared=0"):
            self.beside("dojo_brc_stage", "zealots", 91, lambda _, line=line: line)

    def test_a_damaged_line_of_dungeon_clear_s_beside_a_whole_one_shows_nothing(self):
        dc = "a line of its world's DungeonClear.log can't be read"
        for tag in ("TESTPLAN tp-1 launched", "TESTRUN tr-tp-1 running", "TESTRUN END tr-tp-1"):
            self.beside(tag, "zealots", 91, lambda line: line[:line.index(tag) + len(tag)], lambda line: line[:line.index(tag) + 9],
                        lambda line: line[:line.index(tag) + len(tag) - 2], lambda line: line[:20], lambda line: line[20:],
                        lambda line: line + line, lambda line: line, why=dc)
        self.beside("TESTRUN tr-tp-1 running", "zealots", 91, lambda line: line.replace("instance 1", "instance 9"),
                    lambda line: line[:line.index(" with")], why=f"{dc}|name two instances")

    def test_a_damaged_line_of_dungeon_clear_s_alone_shows_nothing(self):
        """In the place of the whole one, or any other line that lost its beginning or its end."""
        running = "TESTRUN tr-tp-1 running"
        for n, damage in enumerate((lambda line: [line[:line.index(" with")]], lambda line: [line + "[DC:Ku] x"],
                                    lambda line: [line, "ia] round-camp: with no time in front"], lambda line: [line, line[:20] + "[DC:Ku" + line[:20] + "x"])):
            with self.case(n):
                self.nothing("zealots", 91, lambda line: damage(line) if running in line else [line],
                             "^a line of its world's DungeonClear.log can't be read$")

    def test_a_damaged_word_of_the_steep_pass_in_that_world_shows_nothing(self):
        for file, stamp in (("DungeonClear.log", "2099-01-01 00:00:00 "), ("Server.log", "")):
            for line in ("[", "[DC", "[DC]", "[DC] ", "[DC] s", "[DC] stee", "[DC] steeppass", "0.0[DC] steep pass", "[DC] st0.0",
                         "C] steeppass"):
                with self.case(file, line):
                    self.realm.says[91] = lambda said: [said, stamp + line] if "TESTRUN tr-tp-1 running" in said else [said]
                    if file == "Server.log":
                        self.realm.says[91] = lambda said: [stamp + line, said] if "dojo_brc_stage" in said else [said]
                    report = self.play()
                    self.assertEqual((self.shown(report), len(self.ran())), (dict.fromkeys(TOKENS), 9))
                    self.assertRegex(self.why(report, "stall", 94), "its world's logs tell of the steep pass")

    def test_a_steep_pass_glued_to_an_older_world_s_last_line_is_this_world_s(self):
        """A world that was killed as it wrote leaves a line without its end."""
        early = self.clock.strftime("%Y-%m-%d %H:%M:%S", self.clock.localtime(self.clock.now - 60))
        now = self.clock.strftime("%Y-%m-%d %H:%M:%S", self.clock.localtime(self.clock.now + 60))
        (self.logs / "DungeonClear.log").write_text(f"{early} [DC:Ku{now} {diag.OPENED}\n", encoding="utf-8")
        report = self.play()
        self.assertEqual(self.shown(report), dict.fromkeys(TOKENS))
        self.assertRegex(self.why(report, "stall", 94), "its world's logs tell of the steep pass")

    def test_what_a_world_writes_as_it_starts_and_ends_is_no_run_s(self):
        """Verbatim: the databases' names end like a line of ours whose name has other text behind it."""
        pool = "DatabasePool 'dojobrc_world' opened successfully. 2 total connections running."
        self.realm.says = {None: lambda line: [pool, line] if line.startswith("WORLD: ") else [line], 97: lambda line: [line, *(
            "Server shutdown in 1 second(s).", "Halting process...",
            "Closing down DatabasePool 'dojobrc_world'. Waiting for 0 queries to finish...")
        ] if line.startswith("dojo_brc_mech") else [line]}
        report = self.play()
        self.assertEqual(self.shown(report), ALL_SHOWN)
        log = (Path(report["out"]) / "s1/Server.log").read_text(encoding="utf-8")
        self.assertEqual(log.count("dojobrc_world"), 2)

    def test_a_record_that_the_judge_could_not_read_or_that_is_another_run_s_shows_nothing(self):
        report = self.play()
        state = self.state_of(report)
        for changed, why in ((dict(bossesKilled=None), "record: bad bossesKilled"), (dict(deaths="x"), "record: bad deaths"),
                             (dict(instanceId=None), "record: no instance"), (dict(instanceId="1"), "record: no instance|two inst"),
                             (dict(runId="tr-tp-9"), "record: another run's"), (dict(runId=None), "record: another run's")):
            with self.subTest(changed):
                first = state["runs"][0]
                self.write(report, "state.json", state | dict(runs=[
                    first | dict(record=first["record"] | changed), *state["runs"][1:]]))
                again = brc_control.reread(report["out"])
                self.assertEqual(self.shown(again), ALL_SHOWN | {"zealots": None})
                self.assertRegex(self.why(again, "zealots", 91), why)

    def test_a_run_with_a_harness_fault_shows_nothing(self):
        with self.case("no record"):
            self.realm.plays["brc-corla", 91] = "norecord"
            self.nothing("zealots", 91, why="dungeon-clear kept no record of it")
        with self.case("no stage line"):
            self.realm.plays["brc-karsh", 94] = "nostage"
            self.nothing("stall", 94, why="no stage line")
        with self.case("rested otherwise"):
            self.realm.rested["tp-1"] = dict(settings=dict(restManaPct=5, restHealthPct=0, smartRest=False))
            report = self.play()  # it stops the call, as in the diagnosis
            self.assertIn("restManaPct 5, not 65", report["error"])
            self.assertEqual((self.ran(), self.shown(report)), (FIRST[:1], dict.fromkeys(TOKENS)))
            self.assertRegex(self.why(report, "zealots", 91), "restManaPct 5, not 65")

    def test_a_run_whose_gear_nobody_can_read_shows_nothing(self):
        report = self.play()
        state = self.state_of(report)
        state["runs"][0]["unsaved"] = "nobody can read it"
        self.write(report, "state.json", state)
        again = brc_control.reread(report["out"])
        self.assertEqual(self.shown(again), ALL_SHOWN | {"zealots": None})
        self.assertEqual(self.why(again, "zealots", 91), "nobody can read it")

    def test_a_person_s_ruling_never_makes_a_try_count(self):
        report = self.play()
        self.write(report, "rulings.json", [dict(plan="tp-1", seed=91, ruling="none", reason="x", by="PM")])
        again = brc_control.reread(report["out"])
        self.assertEqual(self.shown(again), ALL_SHOWN | {"zealots": None})
        self.assertEqual((self.why(again, "zealots", 91), again["left"]), ("a person ruled on it", ["zealots"]))

    # The guard, and worlds that end

    def test_a_try_that_the_guard_held_shows_nothing_and_its_seed_runs_again(self):
        self.pause("tp-1")
        report = self.play()
        self.assertEqual(self.ran(), [("brc-corla", 91), *FIRST])
        self.assertEqual((self.shown(report), [v["plan"] for v in report["voids"]]), (ALL_SHOWN, ["tp-1"]))
        self.assertEqual([t["plan"] for t in self.control(report, "zealots")["tries"]], ["tp-2"])

    def test_a_guard_s_file_that_cannot_be_read_leaves_nothing_shown(self):
        self.pause("tp-1", broken="{")
        report = self.play()
        self.assertEqual((self.ran(), self.shown(report)), (FIRST[:1], dict.fromkeys(TOKENS)))
        self.assertIn("guard-void.json", report["error"])
        self.assertEqual(brc_control.not_shown(report), list(TOKENS))

    def test_a_guard_s_file_that_cannot_be_read_later_leaves_every_control_run_to_play(self):
        report = self.play()
        self.write(report, sets.VOID_FILE, "{")
        again = brc_control.reread(report["out"])
        self.assertEqual((self.shown(again), again["left"], again["finished"]), (dict.fromkeys(TOKENS), list(TOKENS), False))

    def test_a_world_that_goes_down_ends_the_call_and_the_rest_needs_a_reason(self):
        self.realm.plays["brc-corla", 91] = "crash"
        report = self.play()
        self.assertEqual((self.ran(), report["left"]), (FIRST[:1], list(TOKENS)))
        self.assertIn("the world ended by itself", report["error"])
        self.refused("reason", resume=report["out"])
        self.realm.counts[92] = RISES[91]
        again = self.play(resume=report["out"], reason="a loose cable")
        self.assertEqual(self.ran()[1:], [("brc-corla", 92), *FIRST[1:]])  # it launched, so its seed is spent
        self.assertEqual((self.shown(again), self.given), (ALL_SHOWN | {"zealots": (92, 2)}, [OFF, OFF]))
        self.assertRegex(self.why(again, "zealots", 91), "the server went down")
        self.assertIn("a loose cable", brc_control.text(again))

    # What may start

    def test_a_running_world_is_refused(self):
        self.running = True
        for refusal in running_worlds(self.layout):
            with self.subTest(refusal):
                self.refused(refusal, sets.world.WorldError)

    def test_the_same_build_goes_on_in_its_own_folder_and_only_with_a_reason(self):
        self.refused("neither", reason="x")
        first = self.play(only=("zealots",))
        self.assertEqual((self.ran(), first["left"]), (FIRST[:1], ["stall", "skull"]))
        self.assertEqual(brc_control.not_shown(first, ("zealots",)), [])
        self.refused(f"{Path(first['out']).name}: go on there")
        self.refused(f"{Path(first['out']).name}: go on there", reason="x", only=("stall",))
        self.refused("only with --reason", resume=first["out"])
        report = self.play(resume=first["out"], reason="the rest")
        self.assertEqual((self.ran(), self.shown(report)), (FIRST, ALL_SHOWN))

    def test_a_folder_that_launched_nothing_keeps_no_other_from_starting_and_one_cut_off_in_its_first_try_does(self):
        report = self.play(only=("zealots",))
        state = self.state_of(report)
        [entry] = state["runs"]
        self.write(report, "state.json", state | dict(runs=[], inflight=dict(
            set=entry["set"], seed=entry["seed"], session=entry["session"], plan=entry["plan"])))
        self.refused(f"{Path(report['out']).name}: go on there")
        self.write(report, "state.json", state | dict(runs=[]))
        self.assertEqual(self.shown(self.play()), ALL_SHOWN)

    def test_the_same_commits_under_another_binary_play_again_with_a_reason_that_the_report_keeps(self):
        old = Path(self.play()["out"]).name
        self.source = BUILD | dict(worldserver_sha256="9" * 64)
        self.refused(f"{old}, another binary.*--reason")
        report = self.play(reason="built again")
        self.assertEqual([(b["folder"], b["differs"], b["reason"]) for b in report["played_before"]],
                         [(old, ["binary"], "built again")])
        self.assertRegex(brc_control.text(report), rf"{old}: another binary\. Played again .*: built again")

    def test_another_build_starts_afresh(self):
        self.play()
        self.source = BUILD | dict(revisions=REVISIONS | dict(core="9" * 40))
        self.assertEqual((self.shown(self.play()), self.starts), (ALL_SHOWN, 2))

    def test_a_folder_of_control_runs_that_cannot_be_read_is_refused(self):
        for text in (None, "{", "[]", "{}", '{"source": null}'):
            with self.case(text):
                folder = self.root / "data/runs/20261231_000000-brc-control-aaaaaaaa"
                folder.mkdir()
                if text is not None:
                    (folder / "state.json").write_text(text, encoding="utf-8")
                self.refused(f"{folder.name} can't be read")

    def test_a_folder_of_control_runs_is_known_by_what_it_holds_and_not_by_its_name(self):
        """Review M4 on #897, as the rounds know theirs."""
        runs = self.root / "data/runs"
        out = Path(self.play()["out"])
        moved = out.rename(runs / "20261231_000000-old")
        self.refused(f"{moved.name}: go on there")
        state = self.state_of(dict(out=moved))
        self.write(dict(out=moved), "state.json", dict(state, kind=None))
        self.refused(f"{moved.name} can't be read")
        moved.rename(self.root / "elsewhere")
        for name, file, text in (("20261231_000001-old", "state.json", '{"kind": "dojo-brc-control", "source": {'),
                                 ("20261231_000001-old", "control-report.json", "{}")):
            with self.subTest(file):
                folder = runs / name
                folder.mkdir()
                (folder / file).write_text(text, encoding="utf-8")
                self.refused(f"{folder.name} can't be read")
                (folder / file).unlink()
                folder.rmdir()
        (runs / "20261231_000002-brc-control-old.zip").write_text("a file, no folder", encoding="utf-8")
        for n, (name, text) in enumerate((("brc-control-aaaaaaaa", '{"kind": "dojo-brc-rounds", "source": null}'), ("old", "{"),
                                          ("old", '{"kind": null}'), ("old", "[]"), ("old", '{"kind": "dojo-brc-stim"}'))):
            folder = runs / f"20261231_00001{n}-{name}"  # another tool's, or nobody's
            folder.mkdir()
            (folder / "state.json").write_text(text, encoding="utf-8")
        self.assertEqual(self.shown(self.play()), ALL_SHOWN)

    # The folder

    def test_the_report_comes_again_from_the_folder_alone(self):
        report = self.play()
        again = brc_control.reread(report["out"])
        self.assertEqual((again["controls"], again["given"]), (report["controls"], OFF))
        self.assertEqual((Path(report["out"]) / "control-report.txt").read_text(encoding="utf-8"), brc_control.text(again))

    def test_no_other_runner_or_reader_takes_its_folder(self):
        out = Path(self.play()["out"])
        self.assertRegex(out.name, r"^\d{8}_\d{6}-brc-control-[0-9a-f]{8}$")
        self.assertFalse((out / "report.json").exists())
        self.assertEqual(sets.attempts(self.layout, sets.BRC, self.root / "elsewhere", self.source), [])
        self.assertEqual(sets._stim_runs(self.layout, sets.BRC, self.source), [])
        self.assertIsNone(brc_rounds._launched(out))
        for read in (lambda: brc_diag.reread(out), lambda: brc_rounds.reread(out), lambda: sets.rejudge(
                self.layout, sets.BRC, out)):
            with self.assertRaises(LayoutError):
                read()
        with self.assertRaisesRegex(LayoutError, "is no folder of control runs"):
            brc_control.reread(self.rounds()["out"])

    def rounds(self, seed=1, letter="wipe", only="corla", **counts):
        """One round on the same build, in a world without settings of its own."""
        self.realm.counts[seed] = counts
        self.realm.plays |= {(TOKENS["zealots"], n): letter for n in (1, 2, 3) if ("brc-corla", n) not in self.realm.plays}
        return brc_rounds.run(self.layout, plan="r4", only=(only,), log=lambda _: None)


class ShownByTest(Played):
    rounds = SessionTest.rounds
    THREE = {"zealots_evolved": 2, "zealot_unbeamed_s_max": 44, "stall_samples": 110, "skull_hits": 4}

    def read(self, *folders, source=None):
        """The judge's lines, and what each folder shows."""
        return brc_control.shown_by([Path(folder) for folder in folders], source or self.build())

    def build(self, **changed):
        return {**self.source, "rows_sha256": sets.basis.digest(self.rows), **changed}

    def counters(self, said):
        return {name: c["value"] for name, c in said["counters"].items()}

    def test_control_runs_give_their_whole_lines_and_the_report_names_them_by_hash(self):
        self.realm.counts[94] = RISES[94] | dict(zealot_unbeamed_s_max=3)
        out = Path(self.play()["out"])
        lines, [said] = self.read(out)
        self.assertEqual([line.split()[0] for line in lines], ["dojo_brc_mech", "dojo_brc_mech", "dojo_brc_mech",
                                                               "dojo_brc_romogg"])
        self.assertEqual((said["folder"], said["kind"], said["nothing"], said["differs"], self.counters(said)),
                         (out.name, "dojo-brc-control", [], [], self.THREE))
        self.assertEqual(said["counters"]["skull_hits"], dict(value=4, by="skull seed 97"))
        self.assertEqual(said["counters"]["zealot_unbeamed_s_max"], dict(value=44, by="zealots seed 91"))
        self.assertEqual((said["worldserver_sha256"], said["logs"]),
                         ("e" * 64, {"s1": raids.fingerprint(out / "s1/Server.log")}))

    def test_a_try_of_the_rounds_gives_its_lines_whether_won_or_lost(self):
        for letter in ("wipe", "kill"):
            with self.case(letter):
                lines, [said] = self.read(self.rounds(letter=letter, mind_controlled=1, flicker_max_10s=2)["out"])
                self.assertEqual((self.counters(said), said["nothing"], len(lines)),
                                 (dict(mind_controlled=1, flicker_max_10s=2), [], 3))
        with self.case("romogg"):
            _, [said] = self.read(self.rounds(only="romogg-readings")["out"])
            self.assertEqual(self.counters(said), dict(run_bots=1, stuck_bots=2))

    def test_a_run_that_shows_too_little_gives_nothing_and_is_named(self):
        self.realm.counts[91] = RISES[91] | dict(beam_plans=3)
        self.realm.says[94] = lambda line: [] if line.startswith("dojo_brc_mech") else [line]
        _, [said] = self.read(self.play()["out"])
        self.assertEqual(said["nothing"], ["zealots seed 91: beam_plans reads 3", "stall seed 94: dojo_brc_mech: missing"])
        self.assertEqual(self.counters(said), dict(skull_hits=4))

    def test_a_damaged_line_beside_a_whole_one_gives_nothing_either_later_or_from_a_round(self):
        def cut(tag, damage=lambda line: line[:-9]):
            return lambda line: [line, damage(line)] if line.startswith(tag) else [line]

        def nameless(line):
            return re.sub(r" instance=\d+", "", line)
        with self.case("control"):
            self.realm.says[97] = cut("dojo_brc_romogg")
            _, [said] = self.read(self.play()["out"])
            self.assertEqual(self.counters(said), {k: v for k, v in self.THREE.items() if k != "skull_hits"})
            self.assertRegex("; ".join(said["nothing"]), "^skull seed 97: .*a dojo_brc_romogg line can't be read")
        for n, damaged in enumerate((("dojo_brc_romogg",), ("dojo_brc_mech",), ("dojo_brc_end",),
                                     ("dojo_brc_romogg", nameless), ("dojo_brc_mech", nameless))):
            with self.case("rounds", n):
                self.realm.says[1] = cut(*damaged)
                _, [said] = self.read(self.rounds(only="romogg-readings", skull_hits=9)["out"])
                self.assertEqual([x for x in said["nothing"] if "can't be read" in x or "dojo_brc_mech: " in x], said["nothing"])
                # one that names no instance may be of the run behind it as well, where it stands between the two
                self.assertEqual([x.split(":")[0] for x in said["nothing"]],
                                 [f"romogg-readings seed {seed}" for seed in ((1, 2) if n == 4 else (1,))])
                self.assertNotIn("skull_hits", said["counters"])
        with self.case("a round's record"):
            out = Path(self.rounds(skull_hits=9)["out"])
            state = self.state_of(dict(out=out))
            state["runs"][0]["record"]["deaths"] = None
            self.write(dict(out=out), "state.json", state)
            _, [said] = self.read(out)
            self.assertEqual((said["nothing"], said["counters"].get("skull_hits")), (["corla seed 1: record: bad deaths"], None))

    def test_a_try_whose_own_counter_stayed_at_0_still_gives_the_others(self):
        self.realm.counts[91] = dict(zealot_unbeamed_s_max=29)
        _, [said] = self.read(self.play(only=("zealots",))["out"])
        self.assertEqual((self.counters(said), said["nothing"]), (dict(zealot_unbeamed_s_max=29), []))

    def test_a_run_that_the_guard_held_gives_nothing_and_is_named(self):
        for name, play in (("zealots seed 91", self.play), ("corla seed 1", lambda: self.rounds(skull_hits=9))):
            with self.case(name):
                self.pause("tp-1")
                _, [said] = self.read(play()["out"])
                self.assertEqual(said["nothing"], [f"{name}: held by the machine's guard"])

    def test_a_hold_that_the_guard_wrote_later_counts_and_a_file_nobody_can_read_leaves_nothing(self):
        out = Path(self.play()["out"])
        held = dict(rule="r", unreadable=[], void=[dict(hold=1.0, reason="game", at="12:00:05", tries=[
            dict(plan="tp-3", set="skull", seed=97, state="open")])])
        (out / "guard-void.json").write_text(json.dumps(held), encoding="utf-8")
        _, [said] = self.read(out)
        self.assertEqual((said["nothing"], "skull_hits" in said["counters"]), (["skull seed 97: held by the machine's guard"],
                                                                              False))
        (out / "guard-void.json").write_text("{", encoding="utf-8")
        lines, [said] = self.read(out)
        self.assertEqual((lines, said["counters"], len(said["nothing"])), ([], {}, 1))
        self.assertIn("guard-void.json", said["nothing"][0])

    def test_a_round_s_run_without_a_result_of_its_own_gives_nothing(self):
        self.realm.plays["brc-corla", 1] = "norecord"
        _, [said] = self.read(self.rounds(skull_hits=9)["out"])
        self.assertEqual((said["counters"], said["nothing"]), ({}, ["corla seed 1: dungeon-clear kept no record of it"]))

    def test_another_build_gives_nothing_whatever_it_shows(self):
        out = self.play()["out"]
        for why, changed in (("another build's commits", dict(revisions=REVISIONS | dict(playerbots="9" * 40))),
                             ("another build's commits", dict(revisions=None)),
                             ("another worldserver", dict(worldserver_sha256="9" * 64)),
                             ("another worldserver", dict(worldserver_sha256=None)),
                             ("another rows of the world", dict(rows_sha256="9" * 64)),
                             ("another rows of the world", dict(rows_sha256=None))):
            with self.subTest(changed=changed):
                lines, [said] = self.read(out, source=self.build(**changed))
                self.assertEqual((lines, said["counters"], said["nothing"]), ([], {}, [why]))

    def test_a_folder_that_does_not_say_what_it_ran_on_gives_nothing(self):
        out = Path(self.play()["out"])
        state = json.loads((out / "state.json").read_text(encoding="utf-8"))
        for name, why in (("worldserver_sha256", "nobody knows its worldserver"), ("revisions", "another build's commits"),
                          ("rows_sha256", "nobody knows its rows of the world")):
            for source in ({k: v for k, v in state["source"].items() if k != name}, state["source"] | {name: None}):
                with self.subTest(name=name, null=name in source):
                    (out / "state.json").write_text(json.dumps(state | dict(source=source)), encoding="utf-8")
                    for judged_on in (self.build(), source):  # two unknowns are no match either
                        lines, [said] = self.read(out, source=judged_on)
                        self.assertEqual((lines, said["nothing"]), ([], [why]))

    def test_another_config_or_judge_is_named_and_counts(self):
        """The ruling: the same commits, worldserver and rows. What else differs is a person's to read."""
        out = self.play()["out"]
        _, [said] = self.read(out, source=self.build(judge="9" * 40, configs={"worldserver.conf": "2"}))
        self.assertEqual((said["differs"], said["nothing"], self.counters(said)), (["judge", "configs"], [], self.THREE))

    def test_a_log_that_is_not_the_one_its_runner_kept_gives_nothing(self):
        for name in ("Server.log", "DungeonClear.log"):
            with self.case(name):
                out = Path(self.play()["out"])
                with (out / "s1" / name).open("a", encoding="utf-8") as f:
                    f.write("2099-01-01 00:00:00 x\n")
                lines, [said] = self.read(out)
                self.assertEqual((lines, said["counters"], len(said["nothing"])), ([], {}, 3))
                self.assertRegex(said["nothing"][0], "^zealots seed 91: its logs aren't the ones that its runner kept$")
            for there in (True, False):
                with self.case(name, "no hash", there):
                    out = Path(self.play()["out"])
                    state = self.state_of(dict(out=out))
                    state["sessions"][0]["native_logs"][name] = None
                    self.write(dict(out=out), "state.json", state)
                    if not there:
                        (out / "s1" / name).unlink()
                    lines, [said] = self.read(out)
                    self.assertEqual((lines, said["counters"], len(said["nothing"])), ([], {}, 3))
                    self.assertIn("its logs aren't the ones that its runner kept", said["nothing"][0])

    def test_a_folder_named_twice_is_read_once_and_two_folders_are_both_read(self):
        control, rounds = self.play()["out"], self.rounds(mind_controlled=1)["out"]
        once, _ = self.read(control)
        self.assertEqual(self.read(control, Path(control) / "s1/..")[0], once)
        lines, said = self.read(control, rounds)
        self.assertEqual(([s["folder"] for s in said], len(lines)), ([Path(control).name, Path(rounds).name], len(once) + 3))

    def test_what_is_neither_kind_or_not_settled_is_refused(self):
        old, out = self.diag(only=("corla",))["out"], Path(self.play()["out"])
        state = json.loads((out / "state.json").read_text(encoding="utf-8"))
        with self.assertRaisesRegex(LayoutError, "of control runs or of the rounds, and .*-brc-diag-.* is neither"):
            self.read(old)
        with self.assertRaisesRegex(LayoutError, "no readable state.json"):
            self.read(self.root / "nowhere")
        cut = dict(set="skull", seed=97, session="s1", plan="tp-9", errors_from=0)
        for changed, why in ((dict(inflight=cut), "isn't settled"), (dict(sessions=[dict(name="s1", started_at=1.0)]),
                                                                     "isn't settled"),
                             (dict(runs=[state["runs"][0] | dict(pending=True)]), "isn't settled"),
                             (dict(runs=None), "can't be read"), (dict(sessions=7), "can't be read"),
                             (dict(runs=[dict(state["runs"][0], session="s7")]), "can't be read")):
            with self.subTest(changed=[*changed]):
                (out / "state.json").write_text(json.dumps(state | changed), encoding="utf-8")
                with self.assertRaisesRegex(LayoutError, why):
                    self.read(out)

    def test_a_run_of_a_round_that_its_plan_does_not_know_can_not_be_read(self):
        out = Path(self.rounds()["out"])
        state = self.state_of(dict(out=out))
        state["runs"][0]["set"] = "nope"
        self.write(dict(out=out), "state.json", state)
        try:
            said = f"it was read: {self.read(out)}"
        except (LayoutError, StopIteration) as error:
            said = f"{type(error).__name__}: {error}"
        self.assertRegex(said, f"^LayoutError: --shown-by {out.name}: it can't be read")

    # The sets judged again

    def sets_folder(self):
        """A finished run of the sets on this build whose every bar passes but those that wait for the stimuli, with the
        counters that a good run leaves at 0 at 0 in all of it."""
        out = self.root / "data/runs/20261231_120000-brc-sets-aaaaaaaa"
        (out / "s1").mkdir(parents=True)
        runs, log, i = [], [], 0
        for spec in sets.BRC.specs:
            for seed in spec.seeds():
                i += 1
                log += [line.replace("dojo_brc_pool ", f"dojo_brc_pool instance={i} ") for line in judged.POOLS]
                log += judged.lines(mech=False, pools=())
                log += [judged.ROMOGG.replace("instance=1 ", f"instance={i} "),
                        judged.mech_line().replace("dojo_brc_mech ", f"dojo_brc_mech instance={i} ")]
                record = dict(judged.run(level=spec.level).record, instanceId=i)
                runs.append(dict(set=spec.name, seed=seed, session="s1", plan=f"tp-{i}", run=f"tr-{i}", record=record,
                                 manual=False, gone=False, gear=None))
        (out / "s1/Server.log").write_text("\n".join(log) + "\n", encoding="utf-8")
        paths, layers = sets._paths(self.layout, sets.BRC)
        state = dict(kind="dojo-brc-sets", format=1, source=self.build(), sql=sets.ids.fingerprints(paths + layers), cap=90,
                     overlay="dungeon-gate", rows=self.rows, sessions=[dict(name="s1", native_logs={})], runs=runs,
                     faults=[], inflight=None, set_seeds={s.name: list(s.seeds()) for s in sets.BRC.specs}, mode="read")
        (out / "state.json").write_text(json.dumps(state), encoding="utf-8")
        return out

    def judge(self, out, *folders):
        with patch.object(sets.basis, "named", return_value="a" * 40), patch.object(sets.basis, "merges", return_value=[]):
            report = sets.rejudge(self.layout, sets.BRC, out, **(dict(shown_by=folders) if folders else {}))
        return report, {gate["name"]: gate for gate in report["gates"]}

    def test_the_judge_takes_a_counter_only_from_a_folder_that_was_named(self):
        control, rounds, out = self.play()["out"], self.rounds(mind_controlled=1)["out"], self.sets_folder()
        report, bars = self.judge(out)
        self.assertNotIn("shown_by", report)
        self.assertRegex(bars["G7"]["detail"], "(?s)skull_hits never.*zealots_evolved never.*mind_controlled never")
        self.assertRegex(bars["C1"]["detail"], "stall_samples never above 0")
        self.assertEqual([bars[name]["verdict"] for name in ("G7", "C1", "C4", "C5")], ["no data", "no data", "pass", "pass"])
        report, bars = self.judge(out, control)
        self.assertEqual([bars[name]["verdict"] for name in ("G7", "C1", "C4", "C5")], ["no data", "pass", "pass", "pass"])
        self.assertNotIn("skull_hits never", bars["G7"]["detail"])
        self.assertIn("mind_controlled never", bars["G7"]["detail"])
        report, bars = self.judge(out, control, rounds)
        self.assertEqual([bars[name]["verdict"] for name in ("G7", "C1", "C4", "C5")], ["pass"] * 4)
        kept = json.loads((out / "report.json").read_text(encoding="utf-8"))
        self.assertEqual([said["folder"] for said in kept.get("shown_by", [])], [Path(control).name, Path(rounds).name])

    def test_a_folder_of_another_build_changes_no_bar(self):
        control, rounds, out = self.play()["out"], self.rounds(mind_controlled=1)["out"], self.sets_folder()
        state = json.loads((out / "state.json").read_text(encoding="utf-8"))
        state["source"]["worldserver_sha256"] = "9" * 64
        (out / "state.json").write_text(json.dumps(state), encoding="utf-8")
        _, alone = self.judge(out)
        report, bars = self.judge(out, control, rounds)
        self.assertEqual(bars, alone)
        self.assertEqual([said["nothing"] for said in report.get("shown_by", [])], [["another worldserver"]] * 2)

    # The stimuli of the build show a counter too

    RISEN = dict(skull_hits=4, zealots_evolved=2, mind_controlled=1, stall_samples=110)

    def stimuli(self, label="wipe", shows=RISEN, change=lambda report: None):
        """A stimulus run of this build whose own gates pass, and in this stimulus's instance a mech line with these
        counts."""
        folder = self.root / "data/runs/20261231_110000-brc-stim-bbbbbbbb"
        folder.mkdir(exist_ok=True)
        cases, instances = [], {}
        for i, ((name, arg), bosses) in enumerate(PULLED["brc"].items(), 1):
            said = [line for line in judged.STIMULI.get(name, ()) if arg is None or f"boss={arg} " in line]
            cases.append(dict(name=name, arg=arg, token=f"brc-{i}", observation=dict(
                lines=said, failure="", cleanup=True, facts=dict(instance=i))))
            line = judged.mech_line(shows).replace("dojo_brc_mech ", f"dojo_brc_mech instance={i} ")
            instances[f"brc-{i}"] = dict(pulls=opened("brc", i, *bosses),
                                         shows=[line] if label == name + (f"-{arg}" if arg else "") else [])
        report = dict(kind="dojo-brc-stim", source=self.build(), rows=self.rows, stimuli=cases, instances=instances,
                      gates=[], stopped=True, native_logs={"before-restart": {"Server.log": "7" * 64}})
        change(report)
        (folder / "report.json").write_text(json.dumps(report), encoding="utf-8")
        return folder

    def verdicts(self, bars, *names):
        return [bars[name]["verdict"] for name in names]

    def test_a_stimulus_s_line_shows_a_counter_and_the_report_names_both(self):
        """The one place where no data becomes a pass (PM, 2026-12-31, ruling 2)."""
        out = self.sets_folder()
        _, without = self.judge(out)
        self.assertEqual(self.verdicts(without, "G7", "C1", "G8", "G9", "C8"), ["no data"] * 5)
        folder = self.stimuli("quickkill-karsh")
        report, bars = self.judge(out)
        self.assertEqual(self.verdicts(bars, "G7", "C1", "G8", "G9", "C8"), ["pass"] * 5, bars["G7"]["detail"])
        self.assertEqual({name: bar for name, bar in bars.items() if name not in ("G7", "C1", "G8", "G9", "C8")},
                         {name: bar for name, bar in without.items() if name not in ("G7", "C1", "G8", "G9", "C8")})
        said, = report.get("shown_by", [])
        self.assertEqual({key: said[key] for key in ("folder", "kind", "worldserver_sha256", "logs", "nothing", "differs")},
                         dict(folder=folder.name, kind="dojo-brc-stim", worldserver_sha256="e" * 64, nothing=[],
                              logs={"before-restart": "7" * 64}, differs=[]))
        self.assertEqual({name: c["value"] for name, c in said["counters"].items() if name in self.RISEN}, self.RISEN)
        for c in said["counters"].values():
            self.assertEqual(c["by"], "stimulus quickkill-karsh, dojo_brc_mech instance=4")
            self.assertTrue(c["line"].startswith("dojo_brc_mech instance=4 chain_up=1 "), c["line"])
        text, = sets.shown_text(report)
        self.assertIn(f"shown by {folder.name} (worldserver {'e' * 12}, before-restart/Server.log {'7' * 12}): ", text)
        self.assertIn("skull_hits 4 (stimulus quickkill-karsh, dojo_brc_mech instance=4)", text)
        self.assertEqual(json.loads((out / "report.json").read_text(encoding="utf-8")).get("shown_by"), [said])

    def test_a_counter_at_0_in_the_stimuli_too_stays_no_data(self):
        out = self.sets_folder()
        self.stimuli(shows={})
        report, bars = self.judge(out)
        self.assertEqual(self.verdicts(bars, "G7", "C1", "G8", "G9", "C8"), ["no data"] * 2 + ["pass"] * 3)
        self.assertRegex(bars["G7"]["detail"], "(?s)skull_hits never.*zealots_evolved never.*mind_controlled never")
        self.assertFalse({name for said in report.get("shown_by", []) for name in said["counters"]} & {*self.RISEN})

    def test_the_report_names_the_line_that_shows_the_most(self):
        def change(report):
            for token, hits in (("brc-1", 2), ("brc-3", 5), ("brc-4", 5), ("brc-5", 1)):
                line = judged.mech_line(dict(skull_hits=hits))
                report["instances"][token]["shows"] = [line.replace("_mech ", f"_mech instance={token[4:]} ")]
        out = self.sets_folder()
        self.stimuli(change=change)
        said, = self.judge(out)[0]["shown_by"]
        self.assertEqual((said["counters"]["skull_hits"]["value"], said["counters"]["skull_hits"]["by"]),
                         (5, "stimulus quickkill-corla, dojo_brc_mech instance=3"))

    def test_a_stimulus_that_is_void_or_was_refused_shows_nothing(self):
        for key in ("void", "refused"):
            with self.case(key):
                out = self.sets_folder()
                self.stimuli("quickkill-karsh", change=lambda report, key=key: report["stimuli"][3].update({key: "x"}))
                _, bars = self.judge(out)
                self.assertEqual(self.verdicts(bars, "G7", "C1", "G8", "C8"), ["no data", "no data", "pass", "pass"])

    def test_a_line_that_is_not_whole_shows_nothing_whatever_the_report_holds(self):
        def change(report):
            shows = report["instances"]["brc-1"]["shows"]
            shows[:] = [shows[0] + " x", "x " + shows[0], shows[0].rsplit(" ", 1)[0], shows[0] + " " + shows[0], "", 7]
        out = self.sets_folder()
        self.stimuli(change=change)
        _, bars = self.judge(out)
        self.assertEqual(self.verdicts(bars, "G7", "C1", "G8", "G9", "C8"), ["no data"] * 2 + ["pass"] * 3)

    def test_a_mech_line_glued_to_an_end_line_of_the_pulls_shows_nothing(self):
        """Review of #904, I1: it passed G7 and C1 while the report named no line that shows them."""
        def change(report):
            its = report["instances"]["brc-1"]
            its["pulls"][-1] += f" {its['shows'].pop()}"
        out = self.sets_folder()
        self.stimuli(change=change)
        report, bars = self.judge(out)
        self.assertEqual(self.verdicts(bars, "G7", "C1", "G8", "G9", "C8"), ["no data"] * 3 + ["pass"] * 2)
        self.assertRegex(bars["G7"]["detail"], "(?s)skull_hits never.*zealots_evolved never.*mind_controlled never")
        self.assertEqual(report.get("shown_by"), None)

    def test_a_stimulus_run_of_another_source_shows_nothing(self):
        """The whole source: another config is enough. Such a run gives no pass at all, and one that an earlier judgment
        kept still shows no counter."""
        out = self.sets_folder()
        self.stimuli()
        self.judge(out)
        self.stimuli(change=lambda report: report["source"].update(configs={"worldserver.conf": "2"}))
        report, bars = self.judge(out)
        self.assertEqual(self.verdicts(bars, "G7", "C1", "G8", "G9", "C8"), ["no data"] * 2 + ["pass"] * 3)
        self.assertEqual([(said["counters"], said["nothing"]) for said in report.get("shown_by", [])],
                         [({}, ["another source than the run's"])])

    def test_a_named_folder_and_the_stimuli_are_both_listed(self):
        rounds, out = self.rounds(mind_controlled=1)["out"], self.sets_folder()
        folder = self.stimuli(shows=dict(skull_hits=4, zealots_evolved=2))
        report, bars = self.judge(out, rounds)
        self.assertEqual(self.verdicts(bars, "G7", "C1"), ["pass", "no data"])
        self.assertEqual([said["folder"] for said in report["shown_by"]], [Path(rounds).name, folder.name])

    def test_a_folder_that_is_refused_leaves_the_report_as_it_was(self):
        out = self.sets_folder()
        self.judge(out)
        before = {path.name: path.read_bytes() for path in out.glob("*.json")}
        with self.assertRaisesRegex(LayoutError, "no readable state.json"):
            self.judge(out, self.root / "nowhere")
        self.assertEqual({path.name: path.read_bytes() for path in out.glob("*.json")}, before)

    def test_a_judge_that_takes_none_says_so(self):
        out = self.sets_folder()
        for table in (sets.TOTT, sets.TJS):
            with self.subTest(table.key), self.assertRaisesRegex(LayoutError, "takes no --shown-by yet"):
                sets.rejudge(self.layout, table, out, shown_by=("x",))

    def test_the_folder_its_hashes_its_counters_and_what_gave_nothing_are_printed(self):
        self.realm.counts[91] = RISES[91] | dict(beam_plans=3)
        control, out = Path(self.play(only=("zealots", "skull"))["out"]), self.sets_folder()
        report, _ = self.judge(out, control)
        log = raids.fingerprint(control / "s1/Server.log")[:12]
        self.assertEqual(sets.shown_text(report), [
            f"shown by {control.name} (worldserver {'e' * 12}, s1/Server.log {log}): skull_hits 4 (skull seed 97)",
            f"nothing from {control.name}, zealots seed 91: beam_plans reads 3"])
        self.assertEqual(sets.shown_text({}), [])


class CliTest(unittest.TestCase):
    def call(self, *argv, **report):
        parser = argparse.ArgumentParser()
        cli.add_parser(parser.add_subparsers(dest="command"))
        report = dict(controls=[dict(control=name, shown=dict(seed=1, value=1)) for name in TOKENS]) | report
        with patch.object(cli, "load", return_value="layout"), contextlib.redirect_stdout(io.StringIO()) as printed, \
                patch.object(brc_control, "run", return_value=report) as run, \
                patch.object(brc_control, "reread", return_value=report) as reread, \
                patch.object(brc_control, "text", return_value="told\n"):
            code = cli.run(parser.parse_args(["realm", "--layout", "L", "brc-control", *argv]))
        return run, reread, code, printed.getvalue()

    def test_it_plays_and_reads_again(self):
        run, reread, code, printed = self.call("--only", "stall", "--resume", "D", "--reason", "why")
        run.assert_called_once_with("layout", only=("stall",), resume=Path("D"), reason="why")
        self.assertEqual((reread.called, code, printed), (False, 0, "told\n"))
        run, reread, _, _ = self.call("--report", "D")
        reread.assert_called_once_with(Path("D"))
        self.assertFalse(run.called)

    def test_a_counter_asked_for_and_not_shown_or_an_error_is_exit_code_1(self):
        two = [dict(control=name, shown=name != "skull" and dict(seed=1, value=1)) for name in TOKENS]
        self.assertEqual(self.call(controls=two)[2], 1)
        self.assertEqual(self.call("--report", "D", controls=two)[2], 1)
        self.assertEqual(self.call("--only", "stall", controls=two)[2], 0)
        self.assertEqual(self.call(controls=[])[2], 1)
        self.assertEqual(self.call(error="x")[2], 1)

    def test_nothing_of_the_table_can_be_typed(self):
        for extra in (("--seeds", "91=1"), ("--only", "corla"), ("--settings", "x=0"), ("--shown-by", "D")):
            with self.subTest(extra=extra), contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                self.call(*extra)
        with contextlib.redirect_stderr(io.StringIO()) as told:
            self.assertEqual(self.call("--report", "D", "--only", "stall")[2], 1)
        self.assertIn("--report reads the whole folder again", told.getvalue())

    def test_shown_by_goes_with_judge_alone(self):
        parser = argparse.ArgumentParser()
        cli.add_parser(parser.add_subparsers(dest="command"))
        done = dict(ok=True, out="o", gates=[], left={}, paused=None, shown_by=[])
        with patch.object(cli, "load", return_value="layout"), patch.object(sets, "rejudge", return_value=done) as rejudge, \
                patch.object(sets, "run", return_value=done) as run, patch("builtins.print"), \
                contextlib.redirect_stderr(io.StringIO()):
            base = ["realm", "--layout", "L", "sets", "--dungeon", "brc"]
            self.assertEqual(cli.run(parser.parse_args([*base, "--judge", "D", "--shown-by", "E", "--shown-by", "F"])), 0)
            rejudge.assert_called_once_with("layout", sets.BRC, Path("D"), shown_by=[Path("E"), Path("F")])
            self.assertEqual(cli.run(parser.parse_args([*base, "--shown-by", "E"])), 1)
        self.assertFalse(run.called)


if __name__ == "__main__":
    unittest.main()
