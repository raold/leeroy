"""What tells how far a run got (rule E, review r1 of #820). A bar on a late fight leaves out a run that never got
there, so every line and every count that names a boss or a step of the event has to put the run there. Those that do
are played here, each alone in a run that otherwise ended earlier; the others stand in a short list with the reason
why they tell nothing. The names come from the native sources that write the lines, the observers' golden lines and
the judges' own tags: a new one fails here until it is sorted."""

import re
import unittest
from pathlib import Path

import test_brc_judge as brc_runs
import test_stonecore_judge as sc_runs
import test_tott_judge as tott_runs
import test_vortex_pinnacle_judge as vp_runs
from leeroy_dojo.realm import brc, stonecore, tott, vortex_pinnacle

MODULES = Path(__file__).resolve().parents[2] / "modules"
SOURCES = [p for module in ("mod-dojo", "mod-leeroy") for p in sorted((MODULES / module / "src").rglob("*"))
           if p.suffix in (".cpp", ".h")]
FIXTURES = MODULES / "mod-dojo" / "tests" / "fixtures"
LITERAL = re.compile(r'"((?:[^"\\\n]|\\.)*)"')


def names(prefix, judge):
    """Every line name of a dungeon: in a string of the native sources, in a golden line, or a tag of its judge."""
    def told(text):
        return re.findall(rf"(?<![\w-])(?:dojo_)?{prefix}_\w+", text)
    texts = [text for p in SOURCES for text in LITERAL.findall(p.read_text(encoding="utf-8"))]
    texts += [p.read_text(encoding="utf-8") for p in sorted(FIXTURES.glob(f"{prefix}*_lines.jsonl"))]
    tags = [text for text in LITERAL.findall(Path(judge.__file__).read_text(encoding="utf-8")) if told(text) == [text]]
    return {name for text in texts + tags for name in told(text)}


def counts(prefix, schema):
    """Every count of a dungeon's mech line: the judge's, and those that the observer's golden line has beside them."""
    golden = (FIXTURES / f"{prefix}_lines.jsonl").read_text(encoding="utf-8")
    line, = re.findall(rf'"(dojo_{prefix}_mech [^"]*)"', golden)[:1]
    return set(schema) | set(re.findall(r"(\w+)=", line)) - {"instance"}


def named(prefix):
    """The lines that have a boss= or an entry= field, in their native string or in a golden line."""
    line = rf"((?:dojo_)?{prefix}_\w+)"
    texts = [m for p in SOURCES for m in re.finditer(rf'"{line}[^;]*;', p.read_text(encoding="utf-8"))]
    texts += [m for p in sorted(FIXTURES.glob(f"{prefix}*_lines.jsonl"))
              for m in re.finditer(rf'"{line} [^"]*"', p.read_text(encoding="utf-8"))]
    return {m[1] for m in texts if re.search(r"(?<!\w)(?:boss|entry)=", m[0])}


STIMULUS = "a stimulus's own line, never a set's run"
STOPPED = "why a stimulus or a diagnosis stopped, never a set's run"
DIAGNOSIS = "a diagnosis command's, never a set's run"
CREATED = "written as the instance opens"
MASK = "the done mask says whether he was killed, and without one the run is unread"
NAMED_QUIET = (STIMULUS, STOPPED, DIAGNOSIS, MASK)  # the only reasons why a line that names a boss or a mob is no trace


class TraceCase(unittest.TestCase):
    def sorted_out(self, got, traces, quiet, names_one=()):
        self.assertEqual(sorted(got - set(traces) - set(quiet)), [], "new: a trace, or quiet with its reason")
        self.assertEqual(sorted((set(traces) | set(quiet)) - got), [], "nobody writes it any more")
        self.assertEqual(sorted(set(traces) & set(quiet)), [])
        self.assertEqual([name for name, why in quiet.items() if len(why.split()) < 4], [], "quiet without a reason")
        self.assertEqual([name for name, why in quiet.items() if name in names_one and why not in NAMED_QUIET], [],
                         "it names a boss or a mob: a trace, or quiet for one of the few reasons")


class GuardTest(TraceCase):
    """Second look at #820, S5: a quiet line's reason has to hold, for a boss gets the line of a mob's fight too."""

    def test_a_quiet_line_needs_a_reason(self):
        for why in ("", " ", "x", "no bar"):
            with self.subTest(why=why), self.assertRaisesRegex(AssertionError, "quiet without a reason"):
                self.sorted_out({"dojo_tott_new"}, {}, {"dojo_tott_new": why})

    def test_a_line_that_names_a_boss_or_a_mob_is_quiet_for_a_few_reasons_only(self):
        line = {"dojo_tott_new"}
        for why in (CREATED, "a mob's fight by its entry, no boss and no step: no bar reads it"):
            with self.subTest(why=why), self.assertRaisesRegex(AssertionError, "it names a boss or a mob"):
                self.sorted_out(line, {}, {"dojo_tott_new": why}, line)
            self.sorted_out(line, {}, {"dojo_tott_new": why})
        for why in NAMED_QUIET:
            self.sorted_out(line, {}, {"dojo_tott_new": why}, line)
        self.sorted_out(line, {"dojo_tott_new": ""}, {}, line)

    def test_the_lines_that_name_one_are_found_in_the_native_strings_and_the_golden_lines(self):
        self.assertLessEqual({"tott_encounter", "dojo_tott_trash", "dojo_tott_end", "dojo_tott_stim"}, named("tott"))
        self.assertLessEqual({"dojo_sc_gone", "dojo_sc_gold", "dojo_sc_loot"}, named("sc"))
        self.assertFalse({"dojo_tott_open", "tott_sentry", "tott_progress"} & named("tott"))


class BlackrockTest(TraceCase):
    # The bar that leaves out a run ended before the boss: the first one that this boss's trace has to speak up in.
    BEFORE = {"corla": ("G7", "romogg"), "karsh": ("C9", "corla"), "beauty": ("G7", "karsh"),
              "obsidius": ("C3", "obsidius")}
    EACH = {  # a line of any boss, who stands in it
        "brc_encounter": "brc_encounter boss={} event=wipe ms=40000 alive=0 deaths=5",
        "dojo_brc_fight": "dojo_brc_fight boss={} pull=1 result=wipe ms=40000 tank_loss_pct_s=4.00",
        "dojo_brc_end": "dojo_brc_end instance=7 pull=1 boss={} result=wipe ms=40000 boss_pct=9.50 alive=0 raz=2",
        "dojo_brc_state": "dojo_brc_state instance=7 pull=1 boss={} ms=0 at=engage boss_pct=100.00 trash=none m=none",
        "dojo_brc_trash": "dojo_brc_trash instance=7 pull=1 boss={} ms=900 event=join entry=39994 spawn=1 reason=hit",
        "dojo_brc_death": "dojo_brc_death instance=7 pull=1 boss={} at_ms=21000 player=12 role=t killer=39705"}
    OWN = {"dojo_brc_beam": ("corla", "dojo_brc_beam instance=7 pull=1 member=12 post=0 stacks=71 left_ms=900 "
                                      "back_ms=-1 ended=over died=0 feared=0"),
           "dojo_brc_unbeamed": ("corla", "dojo_brc_unbeamed instance=7 pull=1 zealot=2 x=573.10 y=980.20 from_ms=900 "
                                          "to_ms=16900 ended=taken"),
           "dojo_brc_flat": ("corla", "dojo_brc_flat spell=76561 amount=4000"),  # Gravity Strike is hers alone
           "dojo_brc_karsh": ("karsh", "dojo_brc_karsh instance=7 pull=1 heatwave_hits=2"),
           "dojo_brc_beauty": ("beauty", "dojo_brc_beauty instance=7 pull=1 splash_hits=3"),
           "dojo_brc_obsidius": ("obsidius", "dojo_brc_obsidius instance=7 pull=1 twitchy_t=0")}
    ROMOGG = "of Rom'ogg's pull: he is the first, and only his kill puts a run into one of his bars"
    QUIET = {"dojo_brc_mech": "one line of counts, sorted below", "dojo_brc_pool": CREATED,
             "dojo_brc_stage": "where a trial began, before any pull",
             "dojo_brc_follow": DIAGNOSIS, "dojo_brc_stim": STIMULUS,
             **dict.fromkeys(("dojo_brc_chain", "dojo_brc_window", "dojo_brc_spill", "dojo_brc_skull",
                              "dojo_brc_skull_hit", "dojo_brc_skull_landed"), ROMOGG),
             **dict.fromkeys(("brc_body_changed", "brc_deadline", "brc_entrance_missing", "brc_left_instance",
                              "brc_script_missing", "brc_script_unresolved", "brc_spawns_missing",
                              "brc_wardens_missing"), STOPPED)}
    QUIET_COUNTS = {**dict.fromkeys(("chain_up", "chain_first", "skull_casts", "skull_hits"), ROMOGG),
                    **dict.fromkeys(("raz_stall_near", "raz_near_samples", "stall_samples"),
                                    "counted on the whole way"),
                    "flicker_max_10s": "of Corla's or Karsh's plans, which beam_plans and karsh_plans count by name"}

    def told(self, boss, **over):
        gate, before = self.BEFORE[boss]
        early = brc_runs.ended(before)
        early = {**early, **over, "mech": early["mech"] | over.get("mech", {})}
        return brc_runs.gates(set_82=brc_runs.mixed(early, 1))[gate]

    def test_every_line_that_names_a_boss_is_a_trace_of_him(self):
        self.sorted_out(names("brc", brc), {**self.EACH, **self.OWN, "dojo_brc_romogg": ""}, self.QUIET, named("brc"))
        for boss in self.BEFORE:
            self.assertEqual(self.told(boss).verdict, "pass", boss)
            for line in [x.format(boss) for x in self.EACH.values()] + [x for b, x in self.OWN.values() if b == boss]:
                with self.subTest(line=line):
                    self.assertNotEqual(self.told(boss, extra=[line]).verdict, "pass")
        kill = "dojo_brc_romogg instance=7 pull=1 result=kill chain_t=9000"
        self.assertNotEqual(self.told("corla", extra=[kill]).verdict, "pass")

    def test_every_count_of_a_boss_is_a_trace_of_him(self):
        his = {k for ks in brc.COUNTED.values() for k in ks}
        self.sorted_out(counts("brc", brc.MECH), his | {"dark_command_casts"}, self.QUIET_COUNTS)
        for boss, his in brc.COUNTED.items():
            for count in his:
                with self.subTest(count=count):
                    self.assertNotEqual(self.told(boss, mech={count: 1}).verdict, "pass")

    def test_corla_s_dark_commands_are_a_trace_of_her_unless_they_read_na(self):
        """A number is there only once she is killed, 0 too, and one that can't be read may be that. `na` says that she
        wasn't, so it tells nothing of a run that ended before her."""
        for value in (0, 3, "", "x"):
            with self.subTest(value=value):
                self.assertNotEqual(self.told("corla", mech={"dark_command_casts": value}).verdict, "pass")
        self.assertEqual(self.told("corla", mech={"dark_command_casts": "na"}).verdict, "pass")

    def test_the_counts_that_can_read_na_are_sorted(self):
        """In Blackrock Caverns the plan counters, all four or none; the Throne's mech line writes no na at all."""
        self.assertEqual({k for k, kind in brc.MECH.items() if kind.endswith("|na")}, set(brc.PLAN_COUNTERS))
        self.assertEqual({k for k, kind in tott.MECH.items() if kind.endswith("|na")}, set())
        for boss in self.BEFORE:
            for count in brc.PLAN_COUNTERS:
                with self.subTest(boss=boss, count=count):
                    self.assertEqual(self.told(boss, mech={count: "na"}).verdict, "no data")


def trash(entries, bars):
    return [(f"dojo_tott_trash instance=7 event={event} entry={entry} spawn=5401140 ms=61000", bars)
            for entry in entries for event in ("join", "died", "left")]


class ThroneTest(TraceCase):
    C2, C3 = "C2", "C3"  # C1 leaves no run out: whatever a run says, it had door 1's samples before
    BOSS = {"tott_encounter": "tott_encounter boss={} event=wipe ms=40000 alive=0 deaths=5",
            "dojo_tott_fight": "dojo_tott_fight boss={} pull=1 result=wipe ms=40000 tank_loss_pct_s=4.00",
            "dojo_tott_end": "dojo_tott_end instance=7 pull=1 boss={} result=wipe ms=40000 boss_pct=9.50 alive=0"}
    BOSSES = {"ulthok": (C2,), "ghursha": (C2,), "ozumat": (C2, C3)}
    OWN = {"tott_progress": (("tott_progress from=2 to=3", (C2,)), ("tott_progress from=3 to=4", (C2,)),
                             ("tott_progress from=4 to=5", (C2, C3))),
           "tott_sentry": (("tott_sentry dead=1", (C2,)), ("tott_sentry dead=4", (C2, C3))),
           "tott_enslave": (("tott_enslave player=4103 hp=100.00", (C2,)),),
           "dojo_tott_enslave": (("dojo_tott_enslave player=4103 free_min=3 looks=9 on=9 of=9", (C2,)),),
           "tott_enslave_end": (("tott_enslave_end player=4103 ms=12000 hp=48.20 why=half", (C2,)),),
           "tott_agony_interrupted": (("tott_agony_interrupted spell=1766", (C2,)),),
           "dojo_tott_neptulon": (("dojo_tott_neptulon pull=1 result=wipe min_pct=10", (C2, C3)),),
           "dojo_tott_flat": (("dojo_tott_flat spell=76155 amount=2000", (C2, C3)),),  # Tidal Surge is Ozumat's
           "tott_surge_renewed": (("tott_surge_renewed player=4103", (C2, C3)),),
           # A spawned mob's or boss's fight with the party: the sentries, Ghur'sha and Erunak stand behind Ulthok.
           "dojo_tott_trash": (*trash((40925, 40788, 40825), (C2,)), *trash((40586, 40936, 409250), ()),
                               ("dojo_tott_trash instance=7 event=join entry=40925", (C2,)))}
    QUIET = {"dojo_tott_open": CREATED, "dojo_tott_mech": "one line of counts, sorted below",
             "dojo_tott_stim": STIMULUS, "dojo_tott_regen": STIMULUS,
             **dict.fromkeys(("dojo_tott_diag_case", "dojo_tott_nz_add", "dojo_tott_nz_boss", "dojo_tott_nz_event",
                              "dojo_tott_nz_party", "dojo_tott_r8", "dojo_tott_r8_after", "dojo_tott_r8_damage",
                              "dojo_tott_r8_party", "dojo_tott_r8_release", "dojo_tott_r8_roster"), DIAGNOSIS),
             **dict.fromkeys(("tott_body_changed", "tott_deadline", "tott_entrance_missing", "tott_left_instance",
                              "tott_objects_missing", "tott_script_missing", "tott_script_unresolved",
                              "tott_spawns_missing"), STOPPED)}
    QUIET_COUNTS = {**dict.fromkeys(("nazjar_shields", "geyser_casts", "geyser_hits", "shock_interrupts"),
                                    "Naz'jar's, who stands before the first step a bar begins at"),
                    **dict.fromkeys(("door1_samples", "door1_shut"), "C1's own, which leaves no run out"),
                    "corruptions_before_max": "looked for on the whole way to door 4, from its first second on",
                    "stall_samples": "counted on the whole way"}

    def told(self, gate, **over):
        lost = {name: lost for name, lost, _, _ in tott_runs.MechanicsTest.LATE}[gate]
        early = {**lost, **over, "mech": lost["mech"] | over.get("mech", {})}
        return tott_runs.gates(tott_runs.mixed(early, 1))[gate]

    def test_every_line_that_names_a_boss_or_a_step_is_a_trace_of_it(self):
        self.sorted_out(names("tott", tott), {**self.BOSS, **self.OWN}, self.QUIET, named("tott"))
        lines = [(x.format(boss), bars) for boss, bars in self.BOSSES.items() for x in self.BOSS.values()]
        for line, bars in (*lines, *(row for rows in self.OWN.values() for row in rows)):
            for gate in (self.C2, self.C3):
                with self.subTest(line=line, gate=gate):
                    self.assertEqual(self.told(gate, extra=(line,)).verdict, "no data" if gate in bars else "pass")

    def test_every_count_of_a_boss_or_a_step_is_a_trace_of_it(self):
        behind = {self.C2: tott.COURSE, self.C3: tott.COURSE[tott.COURSE.index("sentry4_dead"):]}
        told = {gate: {k for step in steps for k in tott.COUNTED.get(step, (step,))} for gate, steps in behind.items()}
        self.sorted_out(counts("tott", tott.MECH), told[self.C2] | {"done_mask"}, self.QUIET_COUNTS)
        for gate, own in ((self.C2, "defense_used"), (self.C3, "sentry4_dead")):
            for count in sorted(told[gate] - {own}):
                with self.subTest(count=count, gate=gate):
                    self.assertEqual(self.told(gate, mech={count: 1}).verdict, "no data")
            with self.subTest(count="done_mask", gate=gate):
                self.assertEqual(self.told(gate, mech={"done_mask": 15}).verdict, "no data")


class MaskCase(TraceCase):
    """The Stonecore and the Vortex Pinnacle leave a run out of a boss's bars by its done mask alone, which names his
    kill though every line of it is lost. Without a mask to believe (a torn mech line, or one that contradicts itself or
    a done line) the run is unread for every boss whose done line it lacks, so no other line has to speak up."""
    def mask_decides(self, runs, set_a, judge, bars, lines):
        for boss, bar in bars.items():
            early = {"skip": judge.BOSSES[judge.BOSSES.index(boss):]}
            self.assertEqual(set_a(early)[bar].verdict, "pass", boss)
            lost = [x for x in runs.run_lines() if f"boss={boss}" not in x]
            self.assertEqual(set_a({"log": lost})[bar].verdict, "no data", boss)
            for line in ("", *lines):
                with self.subTest(boss=boss, bar=bar, line=line):
                    log = [*runs.run_lines(**early, mech=False), *([line.format(boss)] if line else [])]
                    self.assertEqual(set_a({"log": log})[bar].verdict, "no data")


class StonecoreTest(MaskCase):
    NAMED = ("dojo_sc_fight boss={} pull=1 result=kill ms=150000 tank_loss_pct_s=2.50",
             "dojo_sc_loot boss={} items=55792 credit=5",
             "dojo_sc_reentry boss={} victim=12 role=dps hazard=well out_ms=600 move=follow")
    # For the bars over a boss's kills. C2 asks more: every line but those of the way to Slabhide's intro is a trace
    # there (StonecoreIntroTest in test_dc_record.py).
    QUIET = {**dict.fromkeys(("sc_encounter", "dojo_sc_fight", "dojo_sc_loot", "dojo_sc_reentry", "dojo_sc_door",
                              "dojo_sc_gone", "dojo_sc_gold", "dojo_sc_m1"), MASK),
             "dojo_sc_intro": "C1 reads every run, and C2 has its own test of all lines",
             "dojo_sc_hit": "names a spell, no boss and no step",
             "dojo_sc_open": CREATED, "dojo_sc_xp": "S5's clear alone, which is read whole or not at all",
             "dojo_sc_mech": "the mask's own line: C4 to C10 need it whole", "dojo_sc_stim": STIMULUS,
             "dojo_sc_step": STIMULUS,
             **dict.fromkeys(("sc_body_changed", "sc_deadline", "sc_left_instance", "sc_objects_missing",
                              "sc_script_missing", "sc_script_unresolved", "sc_spawns_missing"), STOPPED)}

    def test_the_mask_decides_and_every_line_is_sorted(self):
        self.sorted_out(names("sc", stonecore), {}, self.QUIET, named("sc"))
        self.mask_decides(sc_runs, lambda over: sc_runs.judged(a=sc_runs.set_a(replace={4: over})), stonecore,
                          {"slabhide": "C3", "azil": "C8"}, self.NAMED)


class VortexPinnacleTest(MaskCase):
    NAMED = ("dojo_vp_fight boss={} pull=1 result=kill ms=150000 tank_loss_pct_s=2.50",
             "dojo_vp_end boss={} pull=1 result=kill ms=150000 hp_pct=0.50 alive=5",
             "dojo_vp_loot boss={} items=55830 credit=5", "dojo_vp_back boss={} guid=5700213 ms=900000")
    WAY = "no bar leaves a run out by it: C1, C2, C3 and C10 read every run, and it only counts toward their nine"
    QUIET = {**dict.fromkeys(("vp_encounter", "dojo_vp_fight", "dojo_vp_end", "dojo_vp_loot", "dojo_vp_back",
                              "dojo_vp_currents", "dojo_vp_gold"), MASK),
             **dict.fromkeys(("dojo_vp_island", "dojo_vp_port", "dojo_vp_land", "vp_slipstream", "vp_catch"), WAY),
             **dict.fromkeys(("vp_catch_noisland", "vp_relocate", "vp_save"),
                             "the watch lines', which judge nothing"),
             "dojo_vp_hit": "names a spell, no boss and no step",
             "dojo_vp_open": CREATED, "dojo_vp_xp": "S6's clear alone, which is read whole or not at all",
             "dojo_vp_mech": "the mask's own line: a kill's readings need it whole", "dojo_vp_stim": STIMULUS,
             "dojo_vp_step": STIMULUS}

    def test_the_mask_decides_and_every_line_is_sorted(self):
        self.sorted_out(names("vp", vortex_pinnacle), {}, self.QUIET, named("vp"))
        self.mask_decides(vp_runs, lambda over: vp_runs.judged(a=vp_runs.set_a({4: over})), vortex_pinnacle,
                          {"altairus": "C8", "asaad": "C6"}, self.NAMED)
