"""What tells how far a run got (rule E, review r1 of #820). A bar on a late fight leaves out a run that never got
there, so every line and every count that names a boss or a step of the event has to put the run there. Those that do
are played here, each alone in a run that otherwise ended earlier; the others stand in a short list with the reason
why they tell nothing. The names come from the native sources that write the lines, the observers' golden lines and
the judges' own tags: a new one fails here until it is sorted. A line may also name a boss by his entry alone, as the
mob that fought, killed or was killed: EntryTest puts each boss's into every field that can hold one. And no run with
a line that can't be read is left out: TornTest damages every one of them."""

import re
import unittest
from pathlib import Path

import test_brc_judge as brc_runs
import test_stonecore_judge as sc_runs
import test_tjs_judge as tjs_runs
import test_tott_judge as tott_runs
import test_vortex_pinnacle_judge as vp_runs
from leeroy_dojo.realm import brc, gates, stonecore, tjs, tott, vortex_pinnacle

MODULES = Path(__file__).resolve().parents[2] / "modules"
SOURCES = [p for module in ("mod-dojo", "mod-leeroy") for p in sorted((MODULES / module / "src").rglob("*"))
           if p.suffix in (".cpp", ".h")]
FIXTURES = MODULES / "mod-dojo" / "tests" / "fixtures"
LITERAL = re.compile(r'"((?:[^"\\\n]|\\.)*)"')


def strings(source, first):
    """A native source's strings, and in place of the first part of the names that its Start("tag" writes the names."""
    tags = re.findall(r'\bStart\("(\w+)"', source)
    own = re.sub(rf'(\bStart\([^)]*\)\s*{{[^}}]*)"{first}"', r"\1", source) if tags else source
    return LITERAL.findall(own) + [first + tag for tag in tags if own != source]


def names(prefix, judge):
    """Every line name of a dungeon: in a string of the native sources, in a golden line, or a tag of its judge. One
    that a source puts together with Start("tag" is named whole, and any other such name shows as its first part."""
    def told(text):
        return re.findall(rf"(?<![\w-])(?:dojo_)?{prefix}_\w*", text)
    texts = [text for p in SOURCES for text in strings(p.read_text(encoding="utf-8"), f"dojo_{prefix}_")]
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


def fields(prefix):
    """Every (line, field) of a dungeon, in its native strings and its golden lines, but for the mech line's counts."""
    line = rf'"((?:dojo_)?{prefix}_\w+)'
    found = [(m[1], " ".join(LITERAL.findall('"' + m[2]))) for p in SOURCES
             for m in re.finditer(line + r"([^;]*);", p.read_text(encoding="utf-8"))]
    found += [(m[1], m[2]) for p in sorted(FIXTURES.glob(f"{prefix}*_lines.jsonl"))
              for m in re.finditer(line + r'([^"]*)"', p.read_text(encoding="utf-8"))]
    return {(name, key) for name, text in found for key in re.findall(r"(\w+)=", text) if not name.endswith("_mech")}


def values(prefix, key):
    """What a dungeon's lines can hold in this field, by line, as the native statement that writes it picks one: from an
    array of words above it, or one of two."""
    found = {}
    for text in (p.read_text(encoding="utf-8") for p in SOURCES):
        for m in re.finditer(rf'"((?:dojo_)?{prefix}_\w+)[^;]*\b{key}=" \+ (?:(\w+)\[|\([^;?]*\? ("[^;)]*)\))', text):
            words = m[3] or re.findall(rf"\b{m[2]} = {{([^}}]*)}}", text[:m.start()])[-1]
            found.setdefault(m[1], set()).update(LITERAL.findall(words))
    return found


def loose(prefix):
    """The fields that the sources of a dungeon's lines write apart from any name, as a helper of several lines does."""
    name = re.compile(rf'"(?:dojo_)?{prefix}_\w+')
    texts = [text for text in (p.read_text(encoding="utf-8") for p in SOURCES) if name.search(text)]
    return {key for text in texts for part in text.split(";") if not name.search(part)
            for literal in LITERAL.findall(part) for key in re.findall(r"(?:^|\s)(\w+)=", literal)}


STIMULUS = "a stimulus's own line, never a set's run"
STOPPED = "why a stimulus or a diagnosis stopped, never a set's run"
DIAGNOSIS = "a diagnosis command's, never a set's run"
CREATED = "written as the instance opens"
MASK = "the done mask says whether he was killed, and without one the run is unread"
ENTRY = "a mob by its entry: EntryTest puts each boss's in"
# The only reasons why a line that names a boss or a mob is no trace.
NAMED_QUIET = (STIMULUS, STOPPED, DIAGNOSIS, MASK, ENTRY)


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
        "dojo_brc_tank": "dojo_brc_tank instance=7 pull=1 boss={} swings=9 swing_pct_s=2.00 spell_pct_s=1.00 "
                         "other_swing_pct_s=0.50 other_spell_pct_s=0.50 untold_pct_s=0.00",
        "dojo_brc_end": "dojo_brc_end instance=7 pull=1 boss={} result=wipe ms=40000 boss_pct=9.50 alive=0 raz=2",
        "dojo_brc_state": "dojo_brc_state instance=7 pull=1 boss={} ms=0 at=engage boss_pct=100.00 trash=none m=none",
        "dojo_brc_trash": "dojo_brc_trash instance=7 pull=1 boss={} ms=900 event=join entry=39994 spawn=1 reason=hit",
        "dojo_brc_death": "dojo_brc_death instance=7 pull=1 boss={} at_ms=21000 player=12 role=t killer=39705"}
    OWN = {"dojo_brc_beam": ("corla", "dojo_brc_beam instance=7 pull=1 member=12 post=0 stacks=71 left_ms=900 "
                                      "back_ms=-1 ended=over died=0 feared=0"),
           "dojo_brc_unbeamed": ("corla", "dojo_brc_unbeamed instance=7 pull=1 zealot=2 x=573.10 y=980.20 from_ms=900 "
                                          "to_ms=16900 ended=taken"),
           "dojo_brc_flat": ("corla", "dojo_brc_flat spell=76561 amount=4000"),  # Gravity Strike is hers alone
           # A start behind the entrance: the bosses before the one it names are done, and he is next.
           "dojo_brc_stage": ("karsh", "dojo_brc_stage instance=7 from=brc-karsh"),
           "dojo_brc_karsh": ("karsh", "dojo_brc_karsh instance=7 pull=1 heatwave_hits=2"),
           "dojo_brc_beauty": ("beauty", "dojo_brc_beauty instance=7 pull=1 splash_hits=3"),
           "dojo_brc_roar": ("beauty", "dojo_brc_roar instance=7 pull=1 ms=36012 tank=1 heal=0"),
           "dojo_brc_obsidius": ("obsidius", "dojo_brc_obsidius instance=7 pull=1 twitchy_t=0")}
    # The lines of Rom'ogg's pulls that don't name him.
    FIRST = ("dojo_brc_chain instance=7 pull=1 chain=2 up_ms=30500 end_ms=39000 killed=1 end=death anchor=aura",
             "dojo_brc_window instance=7 pull=2 ms=33500 chains=1 casting=1 camp_yd=27.13 "
             "m=12/d/14.40/230.50/912.25/190.00/0/1/8/0/54785/boss/250;98/h/3.46/228.00/905.00/190.50/1/0/0/0/0/none/0",
             "dojo_brc_spill instance=7 pull=1 chain=2 ms=8400 total=0 early=0 pets=0 by=none",
             "dojo_brc_skull instance=7 pull=1 cast=2 at_ms=68000 chains_up=1 alive=5 in_reach=4 rooted_in_reach=3",
             "dojo_brc_skull_hit instance=7 pull=1 cast=2 player=1001 role=t yd=3.46 rooted=1 plan=go raw_dmg=60000",
             "dojo_brc_skull_landed instance=7 pull=1 cast=1 at_ms=45000 alive=4 in_reach=2 rooted_in_reach=2")
    ROMOGG = ("of Rom'ogg's pull, the first: it puts no run into a later one's bars, and one that ended before him may "
              "not have it (test_dc_record.py)")
    QUIET = {"dojo_brc_mech": "one line of counts, sorted below", "dojo_brc_pool": CREATED,
             "dojo_brc_follow": DIAGNOSIS, "dojo_brc_stim": STIMULUS,
             **dict.fromkeys([line.split()[0] for line in FIRST], ROMOGG),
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

    def test_a_line_glued_to_other_text_is_read_all_the_same(self):
        """Review of #820, third look: a log torn in the middle of a line has the next one right behind it."""
        for boss in self.BEFORE:
            whole = [x.format(boss) for x in self.EACH.values()] + [
                f"dojo_brc_fight boss={boss} pull=1 result=kill ms=40000 tank_loss_pct_s=4.00",
                f"dojo_brc_trash instance=7 pull=1 boss=none ms=9 event=died entry={brc.ENTRIES[boss]} spawn=1"]
            own = [x for b, x in self.OWN.values() if b == boss] + [
                f"dojo_brc_{b} instance=7 pull=1 result=kill" for b in (boss,) if b != "corla"]  # none with her name
            for line, glued in [(x, f"x hp={end}{x}") for x in whole + own for end in "9n"] + [
                    (x, "x hp=9" + x.removeprefix("dojo_")) for x in whole]:
                with self.subTest(line=glued):
                    told, again = (gates.told([x], "brc", brc.MET, None, brc.OWN_LINES) for x in (line, glued))
                    self.assertIn(boss, told)
                    self.assertEqual(again, told)
                    dead, again = (gates.dead([x], "brc", brc.ENTRIES) for x in (line, glued))
                    self.assertEqual(dead, {boss} if "result=kill" in line or "event=died" in line else set())
                    self.assertEqual(again, dead)
        for boss, want in (("corla", "no data"), ("obsidius", "fail")):  # he has no reading of the wardens there
            with self.subTest(alone=boss):
                self.assertEqual(self.told(boss, extra=[
                    f"x hp=9brc_encounter boss={boss} event=engage ms=0 alive=5 deaths=0"]).verdict, want)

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
           "dojo_tott_surge": (("dojo_tott_surge pull=1 lacking=1 player=4103 spirit=0 died_ms=na raised_ms=na "
                                "renewed_ms=na blow_ms=420", (C2, C3)), ("dojo_tott_surge pull=1 lacki", (C2, C3))),
           # What the watch writes of Ozumat's fight alone, and of the hall as Ghur'sha's pull begins. No judge reads
           # what they say, but that one stands there puts the run at him.
           "dojo_tott_hurt": (("dojo_tott_hurt instance=7 pull=1 phase=2 player=4101 from=44841 spell=0 hits=3 "
                               "damage=15200 hit_max=6100", (C2, C3)),),
           "dojo_tott_dealt": (("dojo_tott_dealt instance=7 pull=1 phase=2 player=4103 to=44752 hits=41 damage=92400 "
                                "hit_max=6200", (C2, C3)),),
           "dojo_tott_pace": (("dojo_tott_pace instance=7 pull=1 player=4103 s=85 moving=31 idle=22", (C2, C3)),),
           "dojo_tott_death": (("dojo_tott_death instance=7 pull=1 phase=2 player=4101 ms=139500", (C2, C3)),),
           "dojo_tott_sapper": (("dojo_tott_sapper instance=7 pull=1 sapper=2 event=died pct=0.00 ms=130000",
                                 (C2, C3)),),
           "dojo_tott_beast": (("dojo_tott_beast instance=7 pull=1 beast=1 event=comes after=na alive=2 ms=110000",
                                (C2, C3)),),
           "dojo_tott_puddle": (("dojo_tott_puddle instance=7 pull=1 player=4101 s=3", (C2, C3)),),
           "dojo_tott_hall": (("dojo_tott_hall instance=7 pull=1 alive=0 dead=10 absent=0 living=", (C2,)),),
           # A spawned mob's or boss's fight with the party. The wing with the sentries and the corruptions, Ghur'sha
           # and Erunak lie behind Ulthok; Naz'jar and what else fights before the defense system tell nothing.
           "dojo_tott_trash": tuple(
               (f"dojo_tott_trash instance=7 event={event} entry={entry} spawn=5401140 ms=61000", bars)
               for entry, bars in ((40765, (C2,)), (40925, (C2,)), (40923, (C2,)), (40788, (C2,)), (40825, (C2,)),
                                   (44566, (C2, C3)), (40586, ()), (40936, ()), (407880, ()), (4078, ()))
               for event in ("join", "died", "left"))}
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
    """The Stonecore and the Vortex Pinnacle leave a run out of a boss's bars by its done mask, which names his kill
    though every line of it is lost. Without a mask to believe (a torn mech line, or one that contradicts itself or a
    done line) the run is unread for every boss whose done line it lacks. Beside a mask that lacks his kill, a line that
    tells of him while no encounter line does, or one of his death, leaves it unread too."""
    def mask_decides(self, runs, set_a, judge, bars, lines):
        for boss, bar in bars.items():
            early = {"skip": judge.BOSSES[judge.BOSSES.index(boss):]}
            self.assertEqual(set_a(early)[bar].verdict, "pass", boss)
            lost = [x for x in runs.run_lines() if f"boss={boss}" not in x]
            self.assertEqual(set_a({"log": lost})[bar].verdict, "no data", boss)
            for line in ("", *lines):
                with self.subTest(boss=boss, bar=bar, line=line):
                    log = [*runs.run_lines(**early, mech=False), *([line.format(boss)] if line else [])]
                    self.assertEqual(set_a({**early, "log": log})[bar].verdict, "no data")
                    if line:  # beside a whole mech line, whose mask lacks him
                        log = [*runs.run_lines(**early), line.format(boss)]
                        self.assertEqual(set_a({**early, "log": log})[bar].verdict, "no data")
            wiped = [*runs.run_lines(**early), runs.enc(boss, "engage"), runs.enc(boss, "wipe", 40000, 0, 5)]
            self.assertEqual(set_a({**early, "log": wiped})[bar].verdict, "pass", f"{boss} fought, not killed")
            for line in (x for x in lines if re.search("kill|_loot|_back", x)):
                with self.subTest(boss=boss, bar=bar, dead=line):
                    self.assertEqual(set_a({**early, "log": [*wiped, line.format(boss)]})[bar].verdict, "no data")


class StonecoreTest(MaskCase):
    NAMED = ("dojo_sc_fight boss={} pull=1 result=kill ms=150000 tank_loss_pct_s=2.50",
             "dojo_sc_loot boss={} items=55792 credit=5",
             "dojo_sc_reentry boss={} victim=12 role=dps hazard=well out_ms=600 move=follow")
    # For the bars over a boss's kills. C2 asks more: every line but those of the way to Slabhide's intro is a trace
    # there (StonecoreIntroTest in test_dc_record.py).
    QUIET = {**dict.fromkeys(("sc_encounter", "dojo_sc_fight", "dojo_sc_loot", "dojo_sc_reentry", "dojo_sc_door"),
                             MASK),
             "dojo_sc_intro": "C1 reads every run, and C2 has its own test of all lines",
             **dict.fromkeys(("dojo_sc_gone", "dojo_sc_hit", "dojo_sc_gold", "dojo_sc_m1"), ENTRY),
             "dojo_sc_open": CREATED, "dojo_sc_xp": "at the end of every run, wherever that was; only G10 reads it",
             "dojo_sc_mech": "the mask's own line: C4 to C10 need it whole", "dojo_sc_stim": STIMULUS,
             "dojo_sc_step": STIMULUS,
             **dict.fromkeys(("sc_body_changed", "sc_deadline", "sc_left_instance", "sc_objects_missing",
                              "sc_script_missing", "sc_script_unresolved", "sc_spawns_missing"), STOPPED)}

    def test_the_mask_decides_and_every_line_is_sorted(self):
        self.sorted_out(names("sc", stonecore), {}, self.QUIET, named("sc"))
        self.mask_decides(sc_runs, lambda over: sc_runs.judged(a=sc_runs.set_a(replace={4: over})), stonecore,
                          {"slabhide": "C3", "azil": "C8"}, self.NAMED)

    def test_slabhide_s_walls_and_a_boss_s_spells_tell_of_a_pull(self):
        early = {"skip": stonecore.BOSSES[1:]}
        for line, want in (("dojo_sc_door entry=204381 guid=5403003 pull=1 state=closed ms=4000", "no data"),
                           ("dojo_sc_door entry=204381 guid=5403003 pull=0 state=open ms=na", "pass"),
                           ("dojo_sc_hit spell=80807 victim=2 role=dps src=0 ms=9000 pct=4.00 dist=9.00", "no data"),
                           ("dojo_sc_hit spell=81828 victim=2 role=dps src=0 ms=9000 pct=4.00 dist=9.00", "pass")):
            with self.subTest(line=line):
                got = sc_runs.judged(a=sc_runs.set_a(replace={4: {**early, "extra": (line,)}}))["C5"]
                self.assertEqual(got.verdict, want, got.detail)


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
             **dict.fromkeys(("dojo_vp_hit", "dojo_vp_gold"), ENTRY),
             "dojo_vp_open": CREATED, "dojo_vp_xp": "at the end of every run, wherever that was; only G10 reads it",
             "dojo_vp_mech": "the mask's own line: a kill's readings need it whole", "dojo_vp_stim": STIMULUS,
             "dojo_vp_step": STIMULUS}

    def test_the_mask_decides_and_every_line_is_sorted(self):
        self.sorted_out(names("vp", vortex_pinnacle), {}, self.QUIET, named("vp"))
        self.mask_decides(vp_runs, lambda over: vp_runs.judged(a=vp_runs.set_a({4: over})), vortex_pinnacle,
                          {"altairus": "C8", "asaad": "C6"}, self.NAMED)


class EarlyRuns:
    """Each dungeon's bars that leave out a run ended before a boss, and what telling(prefix, boss) gives as lines that
    tell of him, each alone in such a run: none of the bars may pass."""
    # A set's run that ended before the boss, and bars that leave it out: with one of telling()'s lines none may pass.
    # Such a run before the first boss of Blackrock Caverns and of the Throne stands in test_dc_record.py.
    BRC = {"corla": (("romogg", "G7"), ("corla", "C9")), "karsh": (("corla", "C9"), ("karsh", "G7")),
           "beauty": (("karsh", "G7"),), "obsidius": (("obsidius", "G7"), ("obsidius", "C3"))}
    TOTT = {"ulthok": ("C2",), "ghursha": ("C2", "G7"), "ozumat": ("C2", "C3", "C4", "G7", "G12")}
    SC = {"slabhide": ("C3", "C5", "C8", "G7"), "ozruk": ("C8",), "azil": ("C5", "C8", "C9", "C10")}
    VP = {"ertan": ("C5", "C6", "C7"), "altairus": ("C5", "C6", "C7", "C8"), "asaad": ("C5", "C6", "C7")}
    TJS = {"mari": (("AT_MARI", ("C1", "C3", "C5", "C6", "G7")),),
           "lorewalker": (("AT_LOREWALKER", ("C3", "G7", "G12")),),
           "liu": (("AT_COURTYARD", ("C2", "C3", "C5", "G7")), ("AT_LOREWALKER", ("C1",))),
           "sha": (("AT_SHA", ("C1", "C4", "C8")), ("AT_COURTYARD", ("C2",)))}

    def no_pass(self, prefix, boss, bars, judged):
        base = judged(())
        self.assertEqual({bar: base[bar].verdict for bar in bars}, dict.fromkeys(bars, "pass"), boss)
        lines = list(self.telling(prefix, boss))
        self.assertTrue(lines)
        for line in lines:
            got = judged((line,))
            for bar in bars:
                with self.subTest(boss=boss, bar=bar, line=line):
                    self.assertEqual(got[bar].verdict, "no data", got[bar].detail)

    def test_blackrock_caverns(self):
        for boss, rows in self.BRC.items():
            for before, bar in rows:
                early = brc_runs.ended(before)
                self.no_pass("brc", boss, (bar,), lambda extra: brc_runs.gates(
                    set_82=brc_runs.mixed({**early, "extra": list(extra)}, 1)))

    def test_the_throne(self):
        early = {"C2": tott_runs.MechanicsTest.BEFORE_DEFENSE, "C3": tott_runs.MechanicsTest.BEFORE_SENTRY_4}
        for boss, bars in self.TOTT.items():
            for bar in bars:
                lost = early.get(bar) or (early["C3"] if boss == "ozumat" else early["C2"])
                self.no_pass("tott", boss, (bar,), lambda extra: tott_runs.gates(
                    tott_runs.mixed({**lost, "extra": extra}, 1)))

    def test_the_stonecore(self):
        for boss, bars in self.SC.items():
            early = {"skip": stonecore.BOSSES[stonecore.BOSSES.index(boss):]}
            self.no_pass("sc", boss, bars, lambda extra: sc_runs.judged(
                a=sc_runs.set_a(replace={4: {**early, "extra": extra}})))

    def test_the_vortex_pinnacle(self):
        for boss, bars in self.VP.items():
            early = {"skip": vortex_pinnacle.BOSSES[vortex_pinnacle.BOSSES.index(boss):]}
            self.no_pass("vp", boss, bars, lambda extra: vp_runs.judged(
                a=vp_runs.set_a({4: {**early, "at": {"end": extra}}})))

    def test_the_temple_of_the_jade_serpent(self):
        for boss, rows in self.TJS.items():
            for lost, bars in rows:
                early = getattr(tjs_runs, lost)
                self.no_pass("tjs", boss, bars, lambda extra: tjs_runs.judged(
                    a=tjs_runs.set_a({3: {**early, "extra": extra}})))


class EntryTest(EarlyRuns, unittest.TestCase):
    """Codex on #820, 2026-12-30: a boss's entry in any line tells of him as his name does, in the field of a mob that
    fought, killed or was killed. The entries are the judge's own (ENTRIES, MET), and so are the fields that can hold
    one (gates.MOB_FIELDS)."""
    # How a field holds an entry among its other values, as the native source writes it.
    FORM = {"entry": "{}", "killer": "{}", "src": "{}", "casters": "0,{}", "trash": "39994:2,{}:1",
            "taken5": "player/spell:133=900,{}/melee=4100,other=5",
            "zealots": "91/39990/100.00/573.10/980.20/4;92/{}/9.00",
            "m": "11/t/90.00/na/3.00/66.00/0/boss;12/d/81.50/40.00/22.00/66.00/1/{};13/h/70.00/9.00/1.00/2.00/0/none"}
    NATIVE = {  # the observers' own constants, which the judges' lists have to match
        "brc": ("DojoBrc.h", brc, ("Romogg", "Corla", "Karsh", None, "Obsidius")),
        "tott": ("DojoTott.h", tott, ("Nazjar", "Ulthok", "Ghursha", "Ozumat")),
        "sc": ("DojoStonecoreRun.h", stonecore, ("CorborusEntry", "SlabhideEntry", "OzrukEntry", "AzilEntry")),
        "vp": ("DojoVortexPinnacleRun.h", vortex_pinnacle, ("ErtanEntry", "AltairusEntry", "AsaadEntry")),
        "tjs": ("DojoTjsRun.h", tjs, ("Mari", "Lorewalker", "Liu", "Sha"))}
    # Every other field of a line, and what it holds instead. A new one fails here until it is sorted.
    NO_MOB = {
        "a boss's name, which the judges read as such": "boss",
        "a player or a member, by guid or number": "bot ctarget enslaved forced guid member party player victim",
        "a guid or a spawn beside the entry, or in a line that is a trace itself": "add living spawn zealot",
        "a mob's entry in two lines of Ozumat's fight, which are a trace of it themselves, and a word or a number in "
        "every other": "from to",
        "a member's own creatures, or the pool's as the instance opens, which nobody met": "by entries",
        "a spell, an item or money": "blow cast casting copper credit cut_by items spell",
        "a word":
            "by_role case clock end end_cause ended ending engine evade event floor_band hazard intro island "
            "kick mode move name path plan raz reason result role spot state step unit variant why",
        "a yes or no":
            "alive burst_on_chain charmed cut died died_in_cast early engaged feared half heal held hostile in_danger "
            "in_reach killed live los on past post range rooted sel shield spirit summon tank",
        "a time":
            "after after_ms at at_ms back_ms blow_ms channel_end_ms died_ms end_ms first_d_ms first_h_ms first_t_ms "
            "free_min free_ms from_ms held_ms left_ms ms out_ms pup_deaths_ms raised_ms renewed_ms s since_shield_ms "
            "to_ms up_ms",
        "a place or a distance": "box camp_yd danger_yd dist home_yd moved x xy y yd yd_at_free",
        "a health, a power, damage or a share":
            "blow_dmg boss_pct damage dmg_d dmg_h dmg_t enslaved_hp ghursha_hp heal5 hit_max hp hp_pct low_hp max "
            "max_hp min_pct nazjar_hp overkill pct pet_dmg pets power raw_dmg tank_loss_pct_s total "
            "swing_pct_s spell_pct_s other_swing_pct_s other_spell_pct_s untold_pct_s",
        "a count, a number or an amount":
            "absent adds_alive amount anchor beast breath_tank_raw carrying chain chain_bots chains chains_killed "
            "chains_up changed charge_d charge_h charge_t cleave_nontank dead dead_kills deaths dps_alive dps_hit "
            "free_out gained gained5 heal_breaks heal_hit heatwave_hits heatwave_nontank helpers helpers_fighting hits "
            "idle instance killed_d killed_h killed_t lacking level lib_elites_killed limit looks lost melee_far "
            "moving needed no_los of on_chain paying_kills phase pool progress pull pups_at_engage pups_joined "
            "ranged_on_chain reheat_stacks roar_fears roar_fears_t rooted_in_reach rooted_out run_bots runty_hit "
            "sapper shadow_melee shadows_engage shadows_t1 shadows_t2 skull_begun skull_hits skull_landed spawned "
            "splash_hits stacks stuck_bots swings tank_hit twitchy_d twitchy_h twitchy_t veil_max_d veil_max_h veil_max_t "
            "wave wave_alive"}
    # No proof of his pull: a mob of a boss's room or fight that can be fought without him, or nobody knows it can't,
    # or whose lines tell of him without its entry.
    HIS_SPELL = "only his fight summons it, and the lines of its hits tell of him by their spell"
    NO_PROOF = {
        "brc": {**dict.fromkeys((40008, 40011, 40013, 40015), "a pulled puppy neither fetches Beauty nor calls others, "
                                "and dungeon-clear pulls three of them away before her"),
                39987: "evolved zealots patrol the caverns on their own",
                40817: "nothing in the scripts says that a pulled shadow wakes Obsidius"},
        "sc": {42428: "some of Azil's followers fight before her pull",
               43357: "four of these stalkers stand there from the start",
               **dict.fromkeys((43917, 43743, 43159, 43242, 42189, 42355, 42499), HIS_SPELL)},
        "vp": {47305: "four of these stalkers stand there from the start",
               42844: "a stalker that not only Ertan's fight uses",
               **dict.fromkeys((46007, 46387, 46492, 47000, 52019), HIS_SPELL)},
        "tjs": dict.fromkeys((56542, 56586), "the fountains' triggers stand in Mari's room from the start")}
    IS_STIMULUS = re.compile(r"_(?:stim|step)$")  # their own fields' judges type them, and no set's run has one

    def lines(self, prefix, entry):
        """Every line of the dungeon with a field for a mob, the entry in it: whole, cut right behind the entry, and
        with its head torn off."""
        for name, key in sorted(fields(prefix)):
            if key in gates.MOB_FIELDS and not self.IS_STIMULUS.search(name):
                value = self.FORM[key].format(entry)
                cut = value[:value.index(str(entry)) + len(str(entry))]
                yield f"{name} instance=7 pull=1 boss=none {key}={value} ms=900"
                yield f"{name} instance=7 pull=1 {key}={cut}"
                yield f"o_{prefix}_{name.split(prefix + '_')[1]} {key}={value} ms=900"

    def telling(self, prefix, boss):
        return self.lines(prefix, self.NATIVE[prefix][1].ENTRIES[boss])

    def test_every_field_is_sorted(self):
        got = set()
        for prefix in self.NATIVE:
            stimuli = {key for name, key in fields(prefix) if self.IS_STIMULUS.search(name)}
            got |= {key for name, key in fields(prefix) if not self.IS_STIMULUS.search(name)}
            got |= loose(prefix) - stimuli - {"other"}  # the rest of the damage in `taken5`, a value of its own
        other = {key for keys in self.NO_MOB.values() for key in keys.split()}
        self.assertEqual(sorted(got - other - set(gates.MOB_FIELDS)), [], "new: can it hold a mob's entry?")
        self.assertEqual(sorted(other - got), [], "nobody writes it any more")
        self.assertEqual(sorted(other & set(gates.MOB_FIELDS)), [])
        self.assertEqual(set(self.FORM), set(gates.MOB_FIELDS))

    def test_the_judges_entries_are_the_observers_own(self):
        for prefix, (header, judge, names_) in self.NATIVE.items():
            path, = (p for p in SOURCES if p.name == header)
            text = path.read_text(encoding="utf-8")
            self.assertEqual(tuple(judge.ENTRIES), judge.BOSSES)
            for boss, name in zip(judge.BOSSES, names_):
                with self.subTest(dungeon=prefix, boss=boss):
                    entry = judge.ENTRIES[boss]
                    self.assertEqual(judge.MET[entry], boss)
                    if name:
                        self.assertRegex(text, rf"\b{name} = {entry}[,;]")

    def test_a_boss_s_own_mobs_and_spells_are_the_native_sources(self):
        """Each number stands there under a name, and each hit's spell with the boss of the observer's own table."""
        text = "\n".join(p.read_text(encoding="utf-8") for p in SOURCES)
        named = {int(n) for n in re.findall(r"\w = (\d+)\b", text)}
        for prefix, (_, judge, _) in self.NATIVE.items():
            self.assertEqual(sorted(set(judge.MET) - named), [], prefix)
        for lib, judge in (("DojoStonecoreRun", stonecore), ("DojoVortexPinnacleRun", vortex_pinnacle)):
            header, source = ("\n".join(p.read_text(encoding="utf-8") for p in SOURCES if p.name == lib + end)
                              for end in (".h", ".cpp"))
            number = {name: int(n) for name, n in re.findall(r"\b(\w+) = (\d+)\b", header)}
            table = re.search(r" HitRules = \{(.*?)\};", source, re.S)[1]
            with self.subTest(judge=lib):
                self.assertEqual(judge.HIT_SPELLS, {number[key] if key in number else int(key): boss.lower()
                                                    for key, boss in re.findall(r"\{ (\w+), Boss::(\w+)", table)})

    def test_a_mob_that_can_be_fought_without_its_boss_proves_nothing(self):
        for prefix, mobs in self.NO_PROOF.items():
            judge = self.NATIVE[prefix][1]
            for entry, why in mobs.items():
                self.assertGreater(len(why.split()), 5, "quiet without a reason")
                with self.subTest(entry=entry):
                    self.assertNotIn(entry, judge.MET)
                    for line in self.lines(prefix, entry):
                        self.assertLessEqual(gates.told([line], prefix, judge.MET), {"none"}, line)

    def test_a_run_that_ends_at_the_puppies_never_got_to_beauty(self):
        """PM, 2026-12-30: they are pulled away one by one before her, so that such a run is left out for her."""
        pull = "dojo_brc_{} instance=7 pull=0 boss=none ms={} {}"
        puppies = [line for n, entry in enumerate((40011, 40008, 40013, 40015)) for line in (
            pull.format("trash", 900 + n, f"event=join entry={entry} spawn={5400200 + n} reason=hit"),
            pull.format("state", 1000 + n, f"at=trash trash={entry}:1 m=11/t/90.00/na/3.00/66.00/0/{entry} xy=none"),
            pull.format("death", 2000 + n,
                        f"player=12 role=h killer={entry} taken5={entry}/melee=4100,other=0 heal5=0 alive=4"))]
        for name in ("trash", "state", "death"):
            self.assertIn(f"dojo_brc_{name}", names("brc", brc))
        early = brc_runs.ended("beauty")
        p = brc._Parsed.of(brc_runs.run(**{**early, "extra": puppies}))
        self.assertFalse(p.traced("beauty") or p.lost("beauty", False))
        got, alone = ({name: gate.verdict for name, gate in brc_runs.gates(set_82=brc_runs.mixed(
            {**early, "extra": list(extra)}, 1)).items()} for extra in (puppies, ()))
        self.assertEqual(got, alone)
        self.assertEqual([got[bar] for bar in ("C3", "C9", "G7")], ["pass"] * 3)
        her = pull.format("trash", 3000, "event=join entry=39700 spawn=5400210 reason=hit")
        self.assertTrue(brc._Parsed.of(brc_runs.run(**{**early, "extra": [*puppies, her]})).lost("beauty", False))

    def test_an_entry_is_read_wherever_it_stands_and_only_whole(self):
        for prefix, (_, judge, _) in self.NATIVE.items():
            for entry, step in judge.MET.items():
                for line in self.lines(prefix, entry):
                    with self.subTest(line=line):
                        self.assertIn(step, gates.told([line], prefix, judge.MET))
                for other in (f"{entry}0", str(entry)[:-1], f"1{entry}"):
                    for line in self.lines(prefix, other):
                        with self.subTest(line=line):
                            self.assertNotIn(step, gates.told([line], prefix, judge.MET))
        for line in ("dojo_tott_open entry=39698", "misc_brc_x entry=1", "Creature (entry=39698) has no AI",
                     "dojo_brc_window m=11/t/3.00/1.00/2.00/3.00/0/1/39698/39698/39698/boss/39698 ms=39698",
                     "dojo_brc_spill by=11/d/39698/melee/39698/39698 total=39698", "dojo_brc_pool entries=39698"):
            with self.subTest(line=line):
                self.assertNotIn("karsh", gates.told([line], "brc", brc.MET))

    def test_the_throne_s_own_lines_of_a_boss_are_lost_kills_beside_no_encounter_line(self):
        """The bars over his kills: a line of his fight says that he was fought, and no encounter line tells how it
        ended. The surge's line stands at Ozumat's kill alone."""
        hers = ("tott_enslave", "dojo_tott_enslave", "tott_enslave_end", "tott_agony_interrupted")
        his = ("dojo_tott_neptulon", "dojo_tott_flat", "tott_surge_renewed", "dojo_tott_surge")
        for lacks, own, bars in ((("ghursha", "ozumat"), hers, ("G7",)), (("ozumat",), his, ("G7", "G12", "C4"))):
            for line in (None, *(x for name in own for x, _ in ThroneTest.OWN[name])):
                got = tott_runs.gates(tott_runs.mixed(
                    {**tott_runs.never(*lacks), "flat": (), "extra": (line,) if line else ()}, 1))
                for bar in bars:
                    with self.subTest(line=line, bar=bar):
                        self.assertEqual(got[bar].verdict, "no data" if line else "pass", got[bar].detail)
        wiped = {**tott_runs.never("ozumat"), "flat": (), "wipes": ("ozumat",)}
        surge = ThroneTest.OWN["dojo_tott_surge"][0][0]
        for extra, want in (((), "pass"), ((surge,), "no data"), (("tott_surge_renewed player=4103",), "pass")):
            with self.subTest(wiped=extra):
                got = tott_runs.gates(tott_runs.mixed({**wiped, "extra": extra}, 1))
                self.assertEqual([got[bar].verdict for bar in ("G7", "G12", "C4")], [want] * 3)

    def test_a_boss_s_body_is_his_death(self):
        """His entry in the line of the gold that he left or of a fight that ended with him dead (third look, T2)."""
        for prefix, (_, judge, _) in self.NATIVE.items():
            for boss, entry in judge.ENTRIES.items():
                for line, want in ((f"dojo_{prefix}_gold entry={entry} summon=0 copper=5000 items=", {boss}),
                                   (f"dojo_{prefix}_trash instance=7 event=died entry={entry} spawn=1 ms=9", {boss}),
                                   (f"dojo_{prefix}_trash instance=7 event=left entry={entry} spawn=1 ms=9", set()),
                                   (f"dojo_{prefix}_gold entry={entry}0 summon=0 copper=5000 items=", set())):
                    with self.subTest(line=line):
                        self.assertEqual(gates.dead([line], prefix, judge.ENTRIES), want)
        wiped = {"skip": stonecore.BOSSES[1:], "wipes": ("slabhide",)}
        for extra, want in (((), "pass"), (("dojo_sc_gold entry=43214 summon=0 copper=5000 items=",), "no data")):
            got = sc_runs.judged(a=sc_runs.set_a(replace={4: {**wiped, "extra": extra}}))
            self.assertEqual(got["C3"].verdict, want)
        wiped = {**tott_runs.never("ghursha", "ozumat"), "wipes": ("ghursha",)}
        died = "dojo_tott_trash instance=7 event=died entry=40788 spawn=1 ms=9"
        for extra, want in (((), "pass"), ((died,), "no data")):
            self.assertEqual(tott_runs.gates(tott_runs.mixed({**wiped, "extra": extra}, 1))["G7"].verdict, want)

    def test_a_boss_as_the_killer_in_another_s_pull(self):
        """The line names one boss as the pull and another as the mob."""
        for line in ("dojo_brc_death instance=7 pull=1 boss=romogg at_ms=21000 player=12 role=t killer=39698",
                     "dojo_brc_death instance=7 pull=0 boss=none at_ms=-1 player=12 role=t killer=50284 blow=melee",
                     "dojo_brc_trash instance=7 pull=1 boss=romogg ms=900 event=join entry=39698 spawn=1 reason=hit"):
            with self.subTest(line=line):
                got = brc_runs.gates(set_82=brc_runs.mixed({**brc_runs.ended("corla"), "extra": [line]}, 1))
                self.assertEqual(got["C9"].verdict, "no data", got["C9"].detail)

    def test_a_breach_still_fails_beside_a_run_with_such_a_line(self):
        """It takes a pass away and hides no fail."""
        line = ("dojo_tjs_hit spell=106736 victim=2 role=dps src=56439 ms=900 floor_band=dry pct=9.00",)
        runs = tjs_runs.set_a({3: {**tjs_runs.AT_SHA, "extra": line}, 0: {"mech": {"figments_wrong": 1}}})
        self.assertEqual(tjs_runs.judged(a=runs)["C4"].verdict, "fail")
        line = ("dojo_tott_trash instance=7 event=join entry=44566 spawn=1 ms=9",)
        runs = tott_runs.mixed({**tott_runs.MechanicsTest.BEFORE_SENTRY_4, "extra": line}, 1)
        runs[-1] = tott_runs.run(mech={"door4_after_ms": 2001}, neptulon=1)
        got = tott_runs.gates(runs)
        self.assertEqual((got["C3"].verdict, got["C4"].verdict), ("fail", "fail"))


class TornTest(EarlyRuns, unittest.TestCase):
    """PM, 2026-12-30: a run may only be left out when it can be read in full. One with a line that may have told how
    far it got and has other text glued to it, lacks its head or a field, or holds what never stands there, as a boss
    nobody knows, is unread."""
    JUDGES = {"brc": brc, "tott": tott, "sc": stonecore, "vp": vortex_pinnacle, "tjs": tjs}
    # Blackrock's state line as build f82f048b wrote it, before #842 put where the members stand behind them.
    BEFORE_842 = ("dojo_brc_state instance=2 pull=1 boss=karsh ms=5113 at=tick boss_pct=99.98 trash=39994:1 "
                  "m=179/d/93.58/na/23.58/95.91/0/trash;161/d/100.00/68.28/21.58/95.91/0/trash;"
                  "150/d/100.00/69.35/55.25/100.71/0/trash;98/h/100.00/76.12/39.12/95.83/0/trash;"
                  "103/t/88.95/100.00/1.50/95.68/0/trash")
    OTHER = "Player 'X' attempt to client control 'X'"  # what another thread wrote into a line of ours
    # A whole line of each kind.
    WHOLE = {
        "brc": (*(x.format("romogg") for name, x in BlackrockTest.EACH.items() if name not in (
                    "dojo_brc_state", "dojo_brc_death")),
                "dojo_brc_state instance=7 pull=1 boss=romogg ms=0 at=engage boss_pct=100.00 trash=39978:2,39980:1 "
                "m=11/t/95.00/na/3.46/191.20/1/chain;13/d/50.00/7.00/18.00/190.00/0/39980 xy=259.25/903.50", BEFORE_842,
                "dojo_brc_death instance=7 pull=0 boss=none at_ms=-1 player=12 role=t killer=env blow=melee "
                "blow_dmg=9000 overkill=12 taken5=player/spell:133=900,39982/melee=4100,other=5 heal5=0 alive=4",
                *(x for _, x in BlackrockTest.OWN.values()), *BlackrockTest.FIRST,
                "dojo_brc_romogg instance=7 pull=1 result=wipe ms=41057 clock=cfh"),
        "tott": (*(x.format("nazjar") for x in ThroneTest.BOSS.values()),
                 *(rows[0][0] for rows in ThroneTest.OWN.values())),
        "sc": ("sc_encounter boss=corborus event=wipe ms=40000 alive=0 deaths=5",
               *(x.format("corborus") for x in StonecoreTest.NAMED),
               "dojo_sc_door entry=204381 guid=5403003 pull=0 state=open ms=na",
               "dojo_sc_gone entry=43391 guid=5403001 ms=3000", "dojo_sc_gold entry=42808 summon=0 copper=9 items=",
               "dojo_sc_m1 entry=43430 ms=2500",
               "dojo_sc_intro intro=slabhide step=sent ms=400000 progress=1",
               "dojo_sc_hit spell=81828 victim=2 role=dps src=0 ms=9000 pct=4.00 dist=9.00"),
        "vp": ("vp_encounter boss=ertan event=wipe ms=40000 alive=0 deaths=5",
               *(x.format("ertan") for x in VortexPinnacleTest.NAMED),
               "dojo_vp_currents pull=1 result=wipe carrying=1 changed=0",
               "dojo_vp_gold entry=45912 summon=0 copper=1673 items=",
               "dojo_vp_hit spell=86309 victim=3 role=dps src=0 ms=45000 pct=38.50"),
        "tjs": ("tjs_encounter boss=mari event=wipe ms=40000 alive=0 deaths=5 reason=evade",
                "dojo_tjs_fight boss=mari pull=1 result=wipe ms=40000 tank_loss_pct_s=4.00 variant=none",
                "dojo_tjs_end instance=7 pull=1 boss=mari result=wipe ms=40000 boss_pct=9.50 alive=0",
                "tjs_engaged boss=mari by=player entry=0", "tjs_credit_lost boss=lorewalker entry=0",
                "tjs_scroll_back path=object",
                "dojo_tjs_hit spell=106267 victim=3 role=dps src=56448 ms=15000 floor_band=dry pct=12.50")}

    COUNTS = "a run without its one whole mech line is unread wherever a count of it tells"
    XP = "one for each member at the end of every run, wherever that was"
    # The native lines that no table holds, and why.
    ELSEWHERE = {
        "brc": {"dojo_brc_mech": COUNTS, "dojo_brc_pool": CREATED, "dojo_brc_follow": DIAGNOSIS,
                "dojo_brc_stim": STIMULUS,
                **{name: why for name, why in BlackrockTest.QUIET.items() if why == STOPPED}},
        "tott": {**ThroneTest.QUIET, "dojo_tott_mech": COUNTS},
        "sc": {"dojo_sc_mech": COUNTS, "dojo_sc_open": CREATED, "dojo_sc_xp": XP,
               **{name: why for name, why in StonecoreTest.QUIET.items() if why in (STIMULUS, STOPPED)}},
        "vp": {"dojo_vp_mech": COUNTS, "dojo_vp_open": CREATED, "dojo_vp_xp": XP,
               **{name: "of the way between the islands, which tells of no boss and leaves no run out" for name in (
                   "dojo_vp_island", "dojo_vp_port", "dojo_vp_land", "vp_slipstream", "vp_catch", "vp_catch_noisland",
                   "vp_relocate", "vp_save")},
               **{name: why for name, why in VortexPinnacleTest.QUIET.items() if why == STIMULUS}},
        "tjs": {"dojo_tjs_mech": COUNTS, "dojo_tjs_open": CREATED, "dojo_tjs_stim": STIMULUS,
                "dojo_tjs_xp": XP + ", once a story was told",
                **dict.fromkeys(("tjs_body_changed", "tjs_deadline", "tjs_entered", "tjs_left_instance",
                                 "tjs_objects_missing", "tjs_script_missing", "tjs_script_unresolved",
                                 "tjs_spawns_missing"), STOPPED)}}

    def torn(self, prefix, line):
        judge = self.JUDGES[prefix]
        return gates.torn([line], prefix, judge.BOSSES, judge.LINES)

    def holds(self, prefix, line):
        return self.JUDGES[prefix].LINES[line.split()[0]].split()

    def damaged(self, prefix, line):
        """The line glued to other text, without its head, cut inside its name or before the field behind the last that
        says something, and each of these fields gone, empty or not a value of its own."""
        name = line.split()[0]
        for front in ("x hp=9", "x hp=n", "dojo_"):
            yield front + line
        for n in (1, 5, 6, 7, 8):
            yield line[n:]
        for n in (len(f"dojo_{prefix}_") if name.startswith("dojo_") else len(prefix) + 1, len(name) - 1, len(name)):
            yield line[:n]
        for key in self.holds(prefix, line):
            for to in ("", f" {key}="):
                yield re.sub(rf" {key}=\S*", to, line, count=1)
        yield line[:line.index(f" {self.holds(prefix, line)[-1]}=")]
        for key in ("boss", *gates.CAN_HOLD):
            for to in ("x", r"-\1", r"\1 {0}=x"):
                if key in self.holds(prefix, line):
                    yield re.sub(rf" {key}=(\S*)", f" {key}=" + to.format(key), line, count=1)

    def telling(self, prefix, boss):
        """The boss's name in a line that no parser reads (the fight line of the Stonecore and its loot have one)."""
        for name in {"sc": ("loot credit=5", "reentry victim=12")}.get(prefix, ("end result=wipe ms=40000",)):
            name, rest = name.split(" ", 1)
            line = f"dojo_{prefix}_{name} instance=7 pull=1 boss={boss} {rest}"
            yield line.replace(f"={boss}", f"=-{boss}")
            yield line.replace(f"={boss}", f"={boss[:-1]}")
            yield line.replace(f" boss={boss}", "")
            yield line[:line.index(boss)]
            yield "x hp=9" + line.replace(f"={boss}", "=x")
            yield line[:line.index(" ")] + self.OTHER
            yield line[:len(f"dojo_{prefix}_") + 2] + self.OTHER
            yield line[line.index("boss="):]

    def test_every_line_that_tells_how_far_a_run_got_is_read(self):
        """The lines are those that a boss's name, a mob's entry or their own name makes a trace above, and each has the
        fields that say so wherever it is written."""
        named = {"brc": {*BlackrockTest.EACH, *BlackrockTest.OWN, "dojo_brc_romogg",
                         *(line.split()[0] for line in BlackrockTest.FIRST)}, "sc": {"dojo_sc_intro"},
                 "tott": {*ThroneTest.BOSS, *ThroneTest.OWN}, "tjs": {*TempleTest.EACH, "tjs_scroll_back"}}
        for prefix, judge in self.JUDGES.items():
            said = {name for name, key in fields(prefix) if key == "boss" or key in gates.MOB_FIELDS}
            said = {name for name in said if not re.search("_(?:stim|step|window|nz_add|nz_event)$", name)}
            if prefix in ("sc", "vp"):
                said |= {f"{prefix}_encounter", *(["dojo_vp_currents"] if prefix == "vp" else [])}
            with self.subTest(dungeon=prefix):
                self.assertEqual(set(judge.LINES), said | named.get(prefix, set()))
                self.assertEqual({x.split()[0] for x in self.WHOLE[prefix]}, said | named.get(prefix, set()))
            for path in sorted(FIXTURES.glob(f"{prefix}*_lines.jsonl")):
                for line in re.findall(rf'"((?:dojo_)?{prefix}_[^"]*)"', path.read_text(encoding="utf-8")):
                    with self.subTest(golden=line[:60]):
                        self.assertFalse(self.torn(prefix, line))

    def test_a_name_put_together_beside_start_is_seen(self):
        """Third review of #857, R4: Start("tag" names its own lines alone."""
        start = 'std::string Start(char const* tag) { return std::string("dojo_tott_") + tag; }\nStart("hurt")\n'
        for more, bare in (("", False), ('x = std::string("dojo_tott_") + k;', True), ('x = "dojo_tott_" + k;', True)):
            with self.subTest(more=more):
                got = strings(start + more, "dojo_tott_")
                self.assertEqual(("dojo_tott_hurt" in got, "dojo_tott_" in got), (True, bare), got)

    def test_no_line_of_the_native_sources_is_forgotten(self):
        """Review of #857, I1: each one is in its judge's table, or stands here with the reason why it can't tell how
        far a run got when it can't be read."""
        for prefix, judge in self.JUDGES.items():
            got = names(prefix, judge)
            with self.subTest(dungeon=prefix):
                self.assertEqual(sorted(got - set(judge.LINES) - set(self.ELSEWHERE[prefix])), [],
                                 "new: a line for LINES, or elsewhere with its reason")
                self.assertEqual(sorted((set(judge.LINES) | set(self.ELSEWHERE[prefix])) - got), [],
                                 "nobody writes it any more")
                self.assertEqual(sorted(set(judge.LINES) & set(self.ELSEWHERE[prefix])), [])
                self.assertEqual([name for name, why in self.ELSEWHERE[prefix].items() if len(why.split()) < 4], [])

    def test_a_step_that_no_intro_has_is_torn(self):
        line = "dojo_sc_intro intro=slabhide step=sent ms=400000 progress=1"
        self.assertFalse(self.torn("sc", line))
        self.assertTrue(self.torn("sc", line.replace("step=sent", "step=sen")))

    def test_a_whole_line_is_read_and_a_damaged_one_is_torn(self):
        for prefix, lines in self.WHOLE.items():
            for line in lines:
                for whole in (line, f"2026-12-30 15:20:14 INFO {line}"):
                    with self.subTest(whole=whole):
                        self.assertFalse(self.torn(prefix, whole))
                for bad in self.damaged(prefix, line):
                    with self.subTest(damaged=bad):
                        self.assertTrue(self.torn(prefix, bad))

    def test_a_table_has_every_field_that_the_native_line_tells_a_boss_by(self):
        """And no line holds a word that gates.CAN_HOLD doesn't know."""
        sometimes = {("dojo_brc_state", "zealots"),  # in Corla's pulls alone
                     ("dojo_brc_window", "m")}  # members and what each casts, no mob's entry (FormatWindow)
        event, result = set(tjs.EVENTS), set()
        for prefix, judge in self.JUDGES.items():
            tells = {x for x in fields(prefix) if x[0] in judge.LINES and x[1] in ("boss", *gates.MOB_FIELDS)}
            has = {(name, key) for name, keys in judge.LINES.items() for key in keys.split()}
            with self.subTest(dungeon=prefix):
                self.assertEqual(tells - has - sometimes, set())
                self.assertLessEqual({x for x in has if x[1] in ("boss", *gates.MOB_FIELDS)}, tells | {
                    (f"{prefix}_encounter", "boss")})
            for name, words in values(prefix, "result").items():
                if name in judge.LINES:
                    has.discard((name, "result"))
                    result |= words
            for name, words in values(prefix, "event").items():
                if name in judge.LINES:
                    has.discard((name, "event"))
                    event |= words
            with self.subTest(dungeon=prefix, unread="a field whose words no source was found for"):
                self.assertEqual({x for x in has if x[1] in ("event", "result")}, {(f"{prefix}_encounter", "event")})
        policy = (MODULES / "mod-leeroy" / "src" / "Lib" / "LeeroyBrcPolicy.cpp").read_text(encoding="utf-8")
        event |= set(re.findall(r'return "(\w+)"', policy[policy.index("EncounterEvent("):].split("\n}\n")[0]))
        event |= {word for p in SOURCES if "TempleOfTheJadeSerpent" in p.parts
                  for word in re.findall(r'\bNote\([^;"]*"(\w+)"', p.read_text(encoding="utf-8"))}
        self.assertEqual(event, set(gates.CAN_HOLD["event"].split("|")))
        self.assertEqual(result, set(gates.CAN_HOLD["result"].split("|")))

    def test_text_written_into_a_line_s_name_or_right_behind_it(self):
        """The rest of the line stands on the next one, is lost, or follows there."""
        for prefix, lines in self.WHOLE.items():
            for line in lines:
                name = line.split()[0]
                for n in range(1, len(name) + 1):
                    with self.subTest(line=name, written_at=n):
                        for other in (self.OTHER, "hazard_avoid_on guid=5"):
                            self.assertTrue(gates.torn([line[:n] + other, line[n:]], prefix,
                                                       self.JUDGES[prefix].BOSSES, self.JUDGES[prefix].LINES))
                        if n >= len(name) - len(name.split(f"{prefix}_", 1)[1]):
                            self.assertTrue(self.torn(prefix, line[:n] + self.OTHER))
                            self.assertTrue(self.torn(prefix, line[:n] + self.OTHER + line[n:]))

    def test_a_line_that_begins_with_a_field_is_torn(self):
        for prefix, lines in self.WHOLE.items():
            for line in lines:
                for at in [m.start() for m in re.finditer(r" \w+=", line)]:
                    with self.subTest(line=line[at:]):
                        self.assertTrue(self.torn(prefix, line[at:]))
                        self.assertTrue(self.torn(prefix, line[at + 1:]))

    def test_a_boss_s_name_without_the_line_s_own_is_torn(self):
        for prefix, lines in self.WHOLE.items():
            for line in lines:
                if "boss" in self.holds(prefix, line) and " boss=none " not in line:
                    for front in ("", "x ", self.OTHER + " "):
                        with self.subTest(line=line, front=front):
                            self.assertTrue(self.torn(prefix, front + line[line.index("boss="):]))
            boss = self.JUDGES[prefix].BOSSES[0]
            for line in (f"dojo_{prefix}_stim name=quickkill boss={boss} auras_left=0", f"x subboss={boss}",
                         f"dojo_{prefix}_open instance=7", f"x boss={boss}s"):
                with self.subTest(quiet=line):
                    self.assertFalse(self.torn(prefix, line))

    def test_a_state_line_is_whole_with_its_members_alone(self):
        """A cut behind a member is the one that nothing shows: the pull's boss and mobs stand before them."""
        line = self.BEFORE_842
        for n in range(line.index(" m=") + 1, len(line)):
            if line[n] != ";":
                with self.subTest(cut_at=line[n - 12:n]):
                    self.assertTrue(self.torn("brc", line[:n]))
        early = brc_runs.ended("obsidius")
        for extra, want in ((line, "pass"), (line[:-3], "no data")):
            got = brc_runs.gates(set_82=brc_runs.mixed({**early, "extra": [extra]}, 1))["C3"]
            self.assertEqual(got.verdict, want, got.detail)

    def test_lines_as_a_real_log_tore_them(self):
        """From the dojo's own console logs of December: another thread wrote into the middle of a line."""
        for prefix, line in (
                ("brc", "brc_encounter boss=romogg evenPlayer 'X' attempt to client control 'X', which is charmed by "
                        "GUID GUID Full: 0xf130009aff0000b1 Type: Creature Entry: 39679  Low: 177"),
                ("tjs", "dojo_tjs_fight boss=sha pullAuras: unknown creature id = 54295 (only need its modelid)"),
                ("tjs", "dojo_tjs_hit spell=0 victim=1 roAuras: unknown creature id = 54295"),
                # The rests of three lines, each on a line of its own.
                ("tjs", "t=done ms=2015 alive=1 deaths=0"), ("tjs", "le=dps src=56439 ms=1481 floor_band=dry pct=30.94"),
                ("brc", "l=645011 spawned=1 limit=1 entries=39980")):
            with self.subTest(line=line):
                self.assertTrue(self.torn(prefix, line))
        for line in ("Creature (entry=39698) has no AI", "misc_sc_x entry=1", "Player boss=x", "World: end of the map"):
            for prefix in self.JUDGES:
                with self.subTest(line=line, dungeon=prefix):
                    self.assertFalse(self.torn(prefix, line))

    def test_a_beam_line_glued_to_another_tells_of_the_leave(self):
        """C4 leaves out a run in which nobody left a beam at 70 stacks. The line says that somebody did."""
        nobody = {"mech": {"beam_left": 0, "beam_return_s_max": 0}}
        line = ("dojo_brc_beam instance=7 pull=1 member=12 post=1 stacks=83 left_ms=900 back_ms=8000 ended=back died=0 "
                "feared=0")
        other = "dojo_brc_fight boss=romogg pull=9 result=wipe ms=40000 tank_loss_pct_s=4.00"
        for extra, want in (((), "pass"), ((other,), "pass"), ((line,), "no data"), ((other + line,), "no data"),
                            ((other[:40] + line,), "no data"), (("x hp=9" + line,), "no data"),
                            ((line.replace("post=1", "post=0"),), "pass"),
                            ((other + line.replace("post=1", "post=0"),), "no data")):
            with self.subTest(extra=extra):
                got = brc_runs.gates(set_82=brc_runs.mixed({**nobody, "extra": list(extra)}, 1))["C4"]
                self.assertEqual(got.verdict, want, got.detail)

    def test_a_run_that_is_not_left_out_keeps_its_reading(self):
        """A torn line takes nothing from a run that killed everybody."""
        for prefix, got in (
                ("brc", lambda x: brc_runs.gates(set_82=[brc_runs.run(extra=[x]) for _ in range(10)])),
                ("tott", lambda x: tott_runs.gates([tott_runs.run(extra=(x,)) for _ in range(10)])),
                ("sc", lambda x: sc_runs.judged(a=sc_runs.set_a(extra=(x,)))),
                ("vp", lambda x: vp_runs.judged(a=vp_runs.set_a(at={"end": (x,)}))),
                ("tjs", lambda x: tjs_runs.judged(a=tjs_runs.set_a(extra=(x,))))):
            with self.subTest(dungeon=prefix):
                self.assertEqual(*({name: gate.verdict for name, gate in got(line).items()}
                                   for line in ("x hp=9" + self.WHOLE[prefix][-1], "")))


class TempleTest(TraceCase):
    EACH = {  # a line of any boss, who stands in it
        "tjs_encounter": "tjs_encounter boss={} event=wipe ms=40000 alive=0 deaths=5 reason=evade",
        "dojo_tjs_fight": "dojo_tjs_fight boss={} pull=1 result=wipe ms=40000 tank_loss_pct_s=4.00 variant=suns",
        "dojo_tjs_end": "dojo_tjs_end instance=7 pull=1 boss={} result=wipe ms=40000",
        "tjs_engaged": "tjs_engaged boss={} by=player entry=0", "tjs_credit_lost": "tjs_credit_lost boss={} entry=0"}
    QUIET = {"dojo_tjs_open": CREATED, "dojo_tjs_stim": STIMULUS,
             "dojo_tjs_mech": "one line of counts, which the bars on late bosses read themselves",
             "dojo_tjs_hit": "a mob by its entry: EntryTest puts each boss's in",
             "dojo_tjs_xp": "at the end of every run that told a story, wherever that was; only G10 reads it",
             **dict.fromkeys(("tjs_body_changed", "tjs_deadline", "tjs_entered", "tjs_left_instance",
                              "tjs_objects_missing", "tjs_script_missing", "tjs_script_unresolved",
                              "tjs_spawns_missing"), STOPPED)}

    def test_every_line_that_names_a_boss_is_a_trace_of_him(self):
        self.sorted_out(names("tjs", tjs), {**self.EACH, "tjs_scroll_back": ""}, self.QUIET)
        for boss, rows in EntryTest.TJS.items():
            for line in (*(x.format(boss) for x in self.EACH.values()), f"tjs_engaged boss={boss}",
                         f"dojo_tjs_end instance=7 pull=1 boss={boss}"):
                for lost, bars in rows:
                    got = tjs_runs.judged(a=tjs_runs.set_a({3: {**getattr(tjs_runs, lost), "extra": (line,)}}))
                    for bar in bars:
                        with self.subTest(line=line, bar=bar):
                            self.assertEqual(got[bar].verdict, "no data", got[bar].detail)
        scroll = {3: {**tjs_runs.AT_LOREWALKER, "extra": ("tjs_scroll_back path=object",)}}
        self.assertEqual(tjs_runs.judged(a=tjs_runs.set_a(scroll))["C3"].verdict, "no data")
