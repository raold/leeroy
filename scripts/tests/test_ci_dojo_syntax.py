#!/usr/bin/env python3
"""scripts/ci/dojo_syntax.py: which files it chooses, what it refuses to call a pass, and the workflow that runs it. A
fake core and a fake compiler; nothing is compiled."""
import contextlib
import io
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "ci"))
import dojo_syntax  # noqa: E402

TESTS = "-DPLAYERBOTS_INTEGRATION_TESTS"  # on every file of a build with the test scenarios
ON = ["-DDOJO_TRAINING_BUILD=1", "-DDOJO_RAID_ACCEPTANCE=1", "-DDOJO_OFFLINE_ACCEPTANCE=1", TESTS]
SCENARIO = "mod-playerbots/src/Test/TestRunner.cpp"
SCENARIO_CODE = "#ifdef PLAYERBOTS_INTEGRATION_TESTS\nint scenario;\n#endif\n"
GUARD = "#if DOJO_TRAINING_BUILD\n#if defined(DOJO_OFFLINE_ACCEPTANCE) && DOJO_OFFLINE_ACCEPTANCE\n"
RUNTIME = "mod-dojo/src/Runtime/"
HAZARD = "mod-leeroy/src/Guild/HazardJob.cpp"
HAZARD_CODE = '#include "HazardJob.h"\n#if defined(DOJO_RAID_ACCEPTANCE)\n#endif\n'
SERIES = """diff --git a/src/Bot/PlayerbotAI.cpp b/src/Bot/PlayerbotAI.cpp
--- a/src/Bot/PlayerbotAI.cpp
+++ b/src/Bot/PlayerbotAI.cpp
--- a/src/Bot/PlayerbotAI.h
+++ b/src/Bot/PlayerbotAI.h
--- /dev/null
+++ b/src/Test/TestRunner.cpp
"""
# Notes each call, and answers like clang to an #error it reaches, a line with BAD, WARN or CRASH.
COMPILER = """import re, sys, tempfile
args = sys.argv[1:]
source = next(a for a in args if a.endswith(".cpp"))
text = open(source, encoding="utf-8").read()
with tempfile.NamedTemporaryFile("w", dir=LOG, delete=False, encoding="utf-8") as log:  # one each: they run at once
    log.write(" ".join(args))
code = 3 if "CRASH" in text else 0
asked = re.search("#if (.*)\\n#error", text)  # the control file's own condition
if asked and eval(re.sub("DOJO_[A-Z_]+", lambda n: str(f"-D{n[0]}=1" in args),
                         re.sub(r"defined[(](\\w+)[)]", lambda n: str(f"-D{n[1]}" in args), asked[1]))
                  .replace("&&", "and").replace("||", "or")):
    print(f"{source}:2:2: error: " + re.search("#error (.*)", text)[1], file=sys.stderr)
    code = BROKEN
if "QUIET" in text:
    print(f"{source}:3:5: error: said without an exit code", file=sys.stderr)
for number, line in enumerate(text.splitlines(), 1):
    if "BAD" in line:
        print(f"{source}:{number}:5: error: no member named 'BAD'", file=sys.stderr)
        code = 1
    if "WARN" in line:
        print(f"/core/shared.h:7:1: warning: unused [-Wunused]\\n{source}:{number}:5: warning: old [-Wold]",
              file=sys.stderr)
sys.exit(code)
"""


class Case(unittest.TestCase):
    """A core with one file of each kind the check chooses, and some it leaves out."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.core, self.build, self.series = self.root / "core", self.root / "build", self.root / "series"
        self.calls = self.root / "calls"
        self.entries = {}
        for folder in (self.build, self.series, self.calls):
            folder.mkdir()
        (self.series / "0001-hook.patch").write_text(SERIES, encoding="utf-8")
        self.compiler(1)
        self.source(RUNTIME + "DojoRaid.cpp", GUARD + "int raid;\n", ON)
        self.source(RUNTIME + "DojoReset.cpp", "#ifndef DOJO_TRAINING_BUILD\n#endif\nint reset;\n", ON[:1])
        self.source("mod-dojo/src/Lib/DojoTott.cpp", "int lib;\n")
        self.source(HAZARD, HAZARD_CODE, ON[1:2])
        self.put("mod-leeroy/src/Guild/HazardJob.h", "#if defined(DOJO_RAID_ACCEPTANCE)\n#endif\n")
        self.source("mod-leeroy/src/LeeroyIntegrations.cpp", "#if LEEROY_HAS_TRANSMOG\n")
        self.source("mod-leeroy/src/Bridge.cpp", "int bridge;\n")
        self.source("mod-playerbots/src/Bot/PlayerbotAI.cpp", "int ai;\n")
        self.source("mod-playerbots/src/Bot/Other.cpp", "int other;\n")
        self.source(SCENARIO, SCENARIO_CODE, [TESTS])
        floors = {name: 1 for name in dojo_syntax.FLOORS}
        self.enterContext(mock.patch.dict(dojo_syntax.FLOORS, floors))
        self.enterContext(mock.patch.object(dojo_syntax.shutil, "which", return_value=None))
        self.enterContext(mock.patch.dict(os.environ, {"GITHUB_STEP_SUMMARY": str(self.root / "summary.md")}))

    def compiler(self, broken):
        text = COMPILER.replace("LOG", repr(str(self.calls))).replace("BROKEN", str(broken))
        (self.root / "cc.py").write_text(text, encoding="utf-8")

    def put(self, name, text):
        path = self.core / "modules" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def source(self, name, text, switches=()):
        path = self.put(name, text)
        argv = [Path(sys.executable).as_posix(), (self.root / "cc.py").as_posix(), "-Werror", *switches,
                f"-I{(self.core / 'modules/mod-playerbots/src/Plan').as_posix()}", "-isystem",
                (self.core / "deps").as_posix(), "-o", f"dir/{path.name}.o", "-c", path.as_posix()]
        self.entries[name] = {"directory": self.build.as_posix(), "file": path.as_posix(),
                              "command": shlex.join(argv)}

    def run_it(self):
        text = json.dumps(list(self.entries.values()))
        (self.build / "compile_commands.json").write_text(text, encoding="utf-8")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = dojo_syntax.main([str(self.core), str(self.build), str(self.series)])
        return code, out.getvalue()

    def called(self):
        return [call.read_text(encoding="utf-8").split() for call in self.calls.iterdir()]

    def compiled(self):
        return sorted(Path(a).name for call in self.called() for a in call if a.endswith(".cpp") and "/modules/" in a)


CHOSEN = ["DojoRaid.cpp", "DojoReset.cpp", "HazardJob.cpp", "LeeroyIntegrations.cpp", "PlayerbotAI.cpp",
          "TestRunner.cpp"]


class Check(Case):
    def test_it_compiles_what_only_a_dojo_build_compiles(self):
        code, out = self.run_it()
        self.assertEqual(self.compiled(), CHOSEN)
        self.assertEqual(code, 0, out)
        self.assertIn("6 of 6 files", out)
        self.assertEqual(len(self.called()), 7)  # and the control file
        for words in self.called():
            with self.subTest(call=words):
                self.assertIn("-fsyntax-only", words)
                self.assertNotIn("-c", words)
                self.assertNotIn("-o", words)
                self.assertGreater(words.index("-Wno-error"), words.index("-Werror"))

    def test_an_error_fails_and_names_the_repositorys_own_line(self):
        self.source(RUNTIME + "DojoRaid.cpp", GUARD + "BAD\n", ON)
        code, out = self.run_it()
        self.assertEqual(code, 1)
        self.assertIn("::error file=modules/mod-dojo/src/Runtime/DojoRaid.cpp,line=3::no member named 'BAD'", out)
        self.assertIn("5 of 6 files", out)
        self.assertEqual(self.compiled(), CHOSEN)  # the others are still read

    def test_an_error_in_a_test_scenario_fails(self):
        self.source(SCENARIO, SCENARIO_CODE.replace("int scenario;", "BAD"), [TESTS])
        code, out = self.run_it()
        self.assertEqual(code, 1)
        self.assertIn("::error file=modules/mod-playerbots/src/Test/TestRunner.cpp,line=2::no member named 'BAD'", out)
        self.assertIn("5 of 6 files", out)

    def test_a_compiler_that_fails_without_a_word_fails(self):
        self.source(RUNTIME + "DojoReset.cpp", "#if DOJO_TRAINING_BUILD\nCRASH\n#endif\n", ON[:1])
        code, out = self.run_it()
        self.assertEqual(code, 1)
        self.assertIn("DojoReset.cpp: exit code 3", out)
        self.assertIn("5 of 6 files", out)

    def test_an_error_said_with_exit_code_0_fails(self):
        self.source(RUNTIME + "DojoRaid.cpp", GUARD + "QUIET\n", ON)
        code, out = self.run_it()
        self.assertEqual(code, 1)
        self.assertIn("5 of 6 files", out)

    def test_warnings_are_counted_once_each_and_do_not_fail(self):
        self.source(RUNTIME + "DojoRaid.cpp", GUARD + "WARN\n", ON)
        self.source(RUNTIME + "DojoReset.cpp", "#ifndef DOJO_TRAINING_BUILD\n#endif\nWARN\n", ON[:1])
        code, out = self.run_it()
        self.assertEqual(code, 0, out)
        self.assertIn("3 different warnings", out)  # the shared header's is the same one twice
        summary = (self.root / "summary.md").read_text(encoding="utf-8")
        self.assertIn("6 of 6 files", summary)
        self.assertIn("3 different warnings", summary)


class NeverGreenAndEmpty(Case):
    def refused(self, *says):
        code, out = self.run_it()
        self.assertEqual(code, 1, out)
        for text in says:
            self.assertIn(text, out)

    def test_fewer_files_than_when_it_was_written(self):
        for name, one_more in zip(dojo_syntax.FLOORS, (3, 2, 3, 2)):
            with self.subTest(rule=name), mock.patch.dict(dojo_syntax.FLOORS, {name: one_more}):
                self.refused(name, f"at least {one_more}")

    def test_a_file_the_build_does_not_know(self):
        for name in (RUNTIME + "DojoReset.cpp", HAZARD, "mod-playerbots/src/Bot/PlayerbotAI.cpp", SCENARIO):
            with self.subTest(file=name), mock.patch.dict(self.entries), \
                    mock.patch.dict(dojo_syntax.FLOORS, {rule: 0 for rule in dojo_syntax.FLOORS}):
                del self.entries[name]
                self.refused(f"{Path(name).name}: it is not in the build")

    def test_a_runtime_file_with_another_ending(self):
        self.put(RUNTIME + "DojoNew.cc", "#if DOJO_TRAINING_BUILD\n#endif\n")
        self.refused("DojoNew.cc: it is not in the build")

    def test_a_file_that_asks_for_a_switch_the_build_does_not_give_it(self):
        for name in (RUNTIME + "Brc/DojoNew.cpp", "mod-dojo/src/Lib/DojoNew.cpp", "mod-leeroy/src/Raid/NewJob.cpp"):
            with self.subTest(file=name), mock.patch.dict(self.entries):
                self.source(name, "#if DOJO_TRAINING_BUILD\n#endif\n")
                self.refused(f"{Path(name).name}: DOJO_TRAINING_BUILD is not 1 for it")
                (self.core / "modules" / name).unlink()

    def test_a_switch_that_is_off(self):
        self.source(RUNTIME + "DojoRaid.cpp", GUARD, [ON[0], ON[1], "-DDOJO_OFFLINE_ACCEPTANCE=0"])
        self.refused("DojoRaid.cpp", "DOJO_OFFLINE_ACCEPTANCE")

    def test_a_leeroy_switch_that_is_off(self):
        self.source(HAZARD, HAZARD_CODE, ["-DDOJO_RAID_ACCEPTANCE=0"])
        self.refused("HazardJob.cpp: DOJO_RAID_ACCEPTANCE is not 1 for it")

    def test_a_scenario_without_its_switch(self):
        self.source(SCENARIO, SCENARIO_CODE)  # it would compile, and be empty
        self.refused("TestRunner.cpp: PLAYERBOTS_INTEGRATION_TESTS is not set for it")

    def test_a_scenario_whose_switch_was_renamed_in_the_code_alone(self):
        self.source(SCENARIO, SCENARIO_CODE.replace("INTEGRATION_TESTS", "SCENARIOS"), [TESTS])
        self.refused("TestRunner.cpp: PLAYERBOTS_SCENARIOS is not set for it")

    def test_a_switch_of_the_scenarios_in_a_file_the_series_changes(self):
        self.source("mod-playerbots/src/Bot/PlayerbotAI.cpp", SCENARIO_CODE)
        self.refused("PlayerbotAI.cpp: PLAYERBOTS_INTEGRATION_TESTS is not set for it")

    def test_a_switch_renamed_in_the_code_alone(self):
        self.source(RUNTIME + "DojoReset.cpp", "#if DOJO_TRAINING\nint reset;\n#endif\n", ON[:1])
        self.refused("DojoReset.cpp", "DOJO_TRAINING_BUILD")

    def test_a_leeroy_switch_renamed_in_the_code_alone(self):
        self.source(HAZARD, HAZARD_CODE.replace("DOJO_RAID_ACCEPTANCE", "DOJO_RAID"), ON[1:2])
        self.refused("HazardJob.cpp: DOJO_RAID is not 1 for it")

    def test_a_leeroy_switch_renamed_in_the_code_and_the_build(self):
        self.source(RUNTIME + "DojoNew.cpp", "#if DOJO_TRAINING_BUILD\n#endif\n", ON[:1])  # the total stays the same
        self.put("mod-leeroy/src/Guild/HazardJob.h", "#if defined(RAID_ACCEPTANCE)\n#endif\n")
        self.source(HAZARD, HAZARD_CODE.replace("DOJO_RAID_ACCEPTANCE", "RAID_ACCEPTANCE"), ["-DRAID_ACCEPTANCE=1"])
        self.refused("a DOJO_ switch outside Runtime/: 0 file(s), at least 1 expected")

    def test_a_switch_the_code_no_longer_asks_for(self):
        self.source(HAZARD, HAZARD_CODE.replace("DOJO_RAID_ACCEPTANCE", "RAID_ACCEPTANCE"), ON[1:2])
        self.refused("HazardJob.cpp: no conditional of it names DOJO_RAID_ACCEPTANCE")

    def test_a_switch_with_a_fallback_in_the_file(self):
        fallback = "#ifndef DOJO_OFFLINE_ACCEPTANCE\n#define DOJO_OFFLINE_ACCEPTANCE 0\n#endif\n"
        self.source(RUNTIME + "DojoReset.cpp", fallback + GUARD, ON[:1])
        self.refused("DojoReset.cpp: DOJO_OFFLINE_ACCEPTANCE is not 1 for it")

    def test_every_form_of_a_conditional(self):
        for form in ("#if {}", "#ifdef {}", "#ifndef {}", "#elif {}", "#elifdef {}", "# if {}", "#if 1 && \\\n    {}"):
            with self.subTest(form=form):
                self.source(RUNTIME + "DojoReset.cpp",
                            f"#if DOJO_TRAINING_BUILD\n{form.format('DOJO_NEW')}\n#endif\n", ON[:1])
                self.refused("DojoReset.cpp: DOJO_NEW is not 1 for it")

    def test_a_header_whose_switch_no_file_that_reads_it_sets(self):
        for asks, reader in (("DOJO_NEW", HAZARD), ("DOJO_RAID_ACCEPTANCE", "mod-leeroy/src/Bridge.cpp")):
            with self.subTest(asks=asks, reader=reader), mock.patch.dict(self.entries):
                self.put("mod-leeroy/src/New.h", f"#if {asks}\n#endif\n")
                self.source(HAZARD, HAZARD_CODE, ON[1:2])
                self.source(reader, '#include "New.h"\n' + (HAZARD_CODE if reader == HAZARD else ""),
                            ON[1:2] if reader == HAZARD else [])
                self.refused(f"New.h: no file that sets {asks} includes it")

    def test_an_optional_header_that_is_missing(self):
        asks = '#if DOJO_TRAINING_BUILD\n#endif\n#if __has_include("Plan.h")\n#endif\n'
        self.source(RUNTIME + "DojoReset.cpp", asks, ON[:1])
        self.refused("DojoReset.cpp: Plan.h is not in its include folders",
                     "the patch that brings it goes to main first, or into the same pull request")
        self.put("mod-playerbots/src/Other/Plan.h", "")  # in the tree, but not where the compiler looks
        self.refused("DojoReset.cpp: Plan.h is not in its include folders")
        for found in ("mod-playerbots/src/Plan/Plan.h", RUNTIME + "Plan.h"):  # on the path, or beside the file
            with self.subTest(found=found):
                path = self.put(found, "")
                self.assertEqual(self.run_it()[0], 0)
                path.unlink()

    def test_an_optional_header_that_an_included_header_asks_for(self):
        self.put(RUNTIME + "DojoReset.h", "#if __has_include(<History.h>)\n#endif\n")
        self.source(RUNTIME + "DojoReset.cpp", '#include "DojoReset.h"\n#if DOJO_TRAINING_BUILD\n#endif\n', ON[:1])
        self.put("mod-leeroy/src/DojoReset.h", "")  # another one of its name doesn't hide it
        self.refused("DojoReset.h: History.h is not in its include folders")
        (self.core / "deps").mkdir()
        (self.core / "deps" / "History.h").write_text("", encoding="utf-8")
        self.assertEqual(self.run_it()[0], 0)

    def test_a_name_the_file_defines_itself_is_no_switch(self):
        self.source(RUNTIME + "DojoReset.cpp",
                    "#if DOJO_TRAINING_BUILD\n#define DOJO_HAS_PLAN 1\n#endif\n#if DOJO_HAS_PLAN\n#endif\n", ON[:1])
        self.assertEqual(self.run_it()[0], 0)

    def test_the_control_file_needs_every_switch(self):
        for off in range(len(ON)):
            with self.subTest(off=ON[off]):
                self.source(RUNTIME + "DojoRaid.cpp", "", ON[:off] + ON[off + 1:])
                self.assertTrue(dojo_syntax.blind(self.entries[RUNTIME + "DojoRaid.cpp"]))
        self.source(RUNTIME + "DojoRaid.cpp", "", ON)
        self.assertFalse(dojo_syntax.blind(self.entries[RUNTIME + "DojoRaid.cpp"]))

    def test_the_control_file_goes_with_a_file_that_has_all_three(self):
        self.source(RUNTIME + "DojoAck.cpp", "#if DOJO_TRAINING_BUILD\n#endif\n", ON[:1])  # first by name
        self.assertEqual(self.run_it()[0], 0)

    def test_no_file_with_all_three_switches(self):
        self.source(RUNTIME + "DojoRaid.cpp", "#if DOJO_TRAINING_BUILD\n#endif\n", ON[:2])
        self.refused("no file gets all three switches")

    def test_a_compiler_that_reports_nothing(self):
        self.compiler(0)
        self.refused("control file")

    def test_a_compiler_that_refuses_the_control_file_for_another_reason(self):
        text = (self.root / "cc.py").read_text(encoding="utf-8")
        (self.root / "cc.py").write_text(text.replace('re.search("#error (.*)", text)[1]', "'no such flag'"),
                                         encoding="utf-8")
        self.refused("control file")

    def test_a_missing_compile_command_list(self):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(dojo_syntax.main([str(self.core), str(self.build), str(self.series)]), 1)
        self.assertIn("compile_commands.json", out.getvalue())


class Repository(unittest.TestCase):
    """The rules against this repository's own files, with the switches that mod-dojo.cmake sets."""

    def test_the_rules_hold_today(self):
        core, series = Path(self.enterContext(tempfile.TemporaryDirectory())), ROOT / "patches/dojo/mod-playerbots"
        for module in ("mod-dojo", "mod-leeroy"):
            shutil.copytree(ROOT / "modules" / module / "src", core / "modules" / module / "src")
        sources = {path: ON if path.parent.name == "Runtime" else {"HazardJob.cpp": ON[1:2],
                                                                   "OfflineRaidJob.cpp": ON[2:]}.get(path.name, [])
                   for path in core.rglob("*.cpp")}
        for name in dojo_syntax.series_files(series):
            sources[core / "modules/mod-playerbots" / name] = [TESTS]
        # Where an optional header can come from: the core, a patch series, or mod-leeroy itself.
        headers = {"SpellHistory.h", *(path.name for path in core.glob("modules/mod-leeroy/src/**/*.h"))}
        for patch in ROOT.glob("patches/mod-*/*.patch"):
            headers.update(re.findall(r"^\+\+\+ b/(?:\S+/)?(\S+\.h)$", patch.read_text(encoding="utf-8"), re.M))
        for path in [*sources, *(core / "headers" / name for name in headers)]:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.touch()
        entries = {path: {"directory": core.as_posix(), "file": path.as_posix(),
                          "command": shlex.join(["cc", *on, "-Iheaders", "-c", path.as_posix()])}
                   for path, on in sources.items()}
        chosen = dojo_syntax.choose(core, entries, series)
        self.assertEqual(dojo_syntax.problems(core, entries, chosen), [])
        # Every file that asks for a switch is checked by itself, so the first floor need not follow each new dungeon.
        # Nothing else speaks up when one of the other rules loses a file: raise those floors with the files.
        runtime, *others = dojo_syntax.FLOORS
        self.assertGreaterEqual(len(chosen[runtime]), dojo_syntax.FLOORS[runtime])
        self.assertEqual({name: len(chosen[name]) for name in others}, {n: dojo_syntax.FLOORS[n] for n in others})


class Workflow(unittest.TestCase):
    TEXT = (ROOT / ".github" / "workflows" / "build.yml").read_text(encoding="utf-8")

    def step(self, name):
        found = re.search(rf"^      - name: {re.escape(name)}\n(.*?)(?=^      - |^      #|\Z)", self.TEXT, re.M | re.S)
        self.assertIsNotNone(found, name)
        return found[1]

    def test_it_runs_on_the_dojos_own_core_even_when_the_build_failed(self):
        configure = self.step("Configure the dojo's training build")
        for text in ("in leeroy/patches/dojo/mod-playerbots/*.patch; do", 'am --3way "$GITHUB_WORKSPACE/$patch" ||',
                     "cmake -S core -B build-dojo ", "-DAC_ENABLE_DOJO=ON", "-DAC_DOJO_RAID_ACCEPTANCE=ON",
                     "-DAC_DOJO_OFFLINE_ACCEPTANCE=ON", "-DPLAYERBOTS_INTEGRATION_TESTS=ON",
                     "-DCMAKE_EXPORT_COMPILE_COMMANDS=ON", "mod-ollama-chat", "mod-transmog",
                     "!cancelled() && steps.configure.outcome == 'success'"):
            self.assertIn(text, configure)
        self.assertIn("id: configure\n", self.step("Configure"))
        check = self.step("Check the dojo's training code for compile errors")
        run = "python3 leeroy/scripts/ci/dojo_syntax.py core build-dojo leeroy/patches/dojo/mod-playerbots"
        self.assertEqual(re.findall(r"^ +run: (.*)$", check, re.M), [run])
        self.assertIn("!cancelled() && steps.dojo.outcome == 'success'", check)
        self.assertNotIn("continue-on-error", self.TEXT)

    def test_a_patch_that_does_not_apply_is_named_and_ends_the_step(self):
        self.assertRegex(self.step("Configure the dojo's training build"),
                         r'\|\|\n +\{ echo "::error file=\$\{patch#leeroy/\}::[^"]+"; exit 1; \}\n +done\n')

    def test_it_comes_after_what_it_changes_and_before_the_cache_is_saved(self):
        names = re.findall(r"^      - name: (.*)$", self.TEXT, re.M)
        order = ["Build", "Build and run the dungeon-clear tests", "Configure the dojo's training build",
                 "Check the dojo's training code for compile errors", "ccache stats", "Save ccache"]
        self.assertEqual([n for n in names if n in order], order)

    def test_a_change_to_the_check_runs_it(self):
        self.assertEqual(self.TEXT.count("'scripts/ci/dojo_syntax.py'"), 2)


if __name__ == "__main__":
    unittest.main()
