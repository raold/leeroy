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
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "ci"))
import dojo_syntax  # noqa: E402

ON = ["-DDOJO_TRAINING_BUILD=1", "-DDOJO_RAID_ACCEPTANCE=1", "-DDOJO_OFFLINE_ACCEPTANCE=1"]
GUARD = "#if DOJO_TRAINING_BUILD\n#if defined(DOJO_OFFLINE_ACCEPTANCE) && DOJO_OFFLINE_ACCEPTANCE\n"
RUNTIME = "mod-dojo/src/Runtime/"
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
if "#error" in text and all(f"-D{n}=1" in args for n in re.findall("DOJO_[A-Z_]+", text)):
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
        self.source("mod-leeroy/src/Guild/HazardJob.cpp", "#if defined(DOJO_RAID_ACCEPTANCE)\n", ON[1:2])
        self.source("mod-leeroy/src/LeeroyIntegrations.cpp", "#if LEEROY_HAS_TRANSMOG\n")
        self.source("mod-leeroy/src/Bridge.cpp", "int bridge;\n")
        self.source("mod-playerbots/src/Bot/PlayerbotAI.cpp", "int ai;\n")
        self.source("mod-playerbots/src/Bot/Other.cpp", "int other;\n")
        self.source("mod-playerbots/src/Test/TestRunner.cpp", "#ifdef PLAYERBOTS_INTEGRATION_TESTS\n")
        floors = {name: 1 for name in dojo_syntax.FLOORS}
        self.enterContext(mock.patch.dict(dojo_syntax.FLOORS, floors))
        self.enterContext(mock.patch.object(dojo_syntax.shutil, "which", return_value=None))
        self.enterContext(mock.patch.dict(os.environ, {"GITHUB_STEP_SUMMARY": str(self.root / "summary.md")}))

    def compiler(self, broken):
        text = COMPILER.replace("LOG", repr(str(self.calls))).replace("BROKEN", str(broken))
        (self.root / "cc.py").write_text(text, encoding="utf-8")

    def source(self, name, text, switches=()):
        path = self.core / "modules" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        argv = [Path(sys.executable).as_posix(), (self.root / "cc.py").as_posix(), "-Werror", *switches, "-o",
                f"dir/{path.name}.o", "-c", path.as_posix()]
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


CHOSEN = ["DojoRaid.cpp", "DojoReset.cpp", "HazardJob.cpp", "LeeroyIntegrations.cpp", "PlayerbotAI.cpp"]


class Check(Case):
    def test_it_compiles_what_only_a_dojo_build_compiles(self):
        code, out = self.run_it()
        self.assertEqual(self.compiled(), CHOSEN)
        self.assertEqual(code, 0, out)
        self.assertIn("5 of 5 files", out)
        self.assertEqual(len(self.called()), 6)  # and the control file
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
        self.assertIn("4 of 5 files", out)
        self.assertEqual(self.compiled(), CHOSEN)  # the others are still read

    def test_a_compiler_that_fails_without_a_word_fails(self):
        self.source(RUNTIME + "DojoReset.cpp", "#if DOJO_TRAINING_BUILD\nCRASH\n#endif\n", ON[:1])
        code, out = self.run_it()
        self.assertEqual(code, 1)
        self.assertIn("DojoReset.cpp: exit code 3", out)
        self.assertIn("4 of 5 files", out)

    def test_an_error_said_with_exit_code_0_fails(self):
        self.source(RUNTIME + "DojoRaid.cpp", GUARD + "QUIET\n", ON)
        code, out = self.run_it()
        self.assertEqual(code, 1)
        self.assertIn("4 of 5 files", out)

    def test_warnings_are_counted_once_each_and_do_not_fail(self):
        self.source(RUNTIME + "DojoRaid.cpp", GUARD + "WARN\n", ON)
        self.source(RUNTIME + "DojoReset.cpp", "#ifndef DOJO_TRAINING_BUILD\n#endif\nWARN\n", ON[:1])
        code, out = self.run_it()
        self.assertEqual(code, 0, out)
        self.assertIn("3 different warnings", out)  # the shared header's is the same one twice
        summary = (self.root / "summary.md").read_text(encoding="utf-8")
        self.assertIn("5 of 5 files", summary)
        self.assertIn("3 different warnings", summary)


class NeverGreenAndEmpty(Case):
    def refused(self, *says):
        code, out = self.run_it()
        self.assertEqual(code, 1, out)
        for text in says:
            self.assertIn(text, out)

    def test_fewer_files_than_when_it_was_written(self):
        for name in dojo_syntax.FLOORS:
            with self.subTest(rule=name), mock.patch.dict(dojo_syntax.FLOORS, {name: 9}):
                self.refused(name, "at least 9")

    def test_a_runtime_file_the_build_does_not_know(self):
        del self.entries[RUNTIME + "DojoReset.cpp"]
        self.refused("DojoReset.cpp")

    def test_a_switch_that_is_off(self):
        self.source(RUNTIME + "DojoRaid.cpp", GUARD, [ON[0], ON[1], "-DDOJO_OFFLINE_ACCEPTANCE=0"])
        self.refused("DojoRaid.cpp", "DOJO_OFFLINE_ACCEPTANCE")

    def test_a_switch_renamed_in_the_code_alone(self):
        self.source(RUNTIME + "DojoReset.cpp", "#if DOJO_TRAINING\nint reset;\n#endif\n", ON[:1])
        self.refused("DojoReset.cpp", "DOJO_TRAINING_BUILD")

    def test_a_name_the_file_defines_itself_is_no_switch(self):
        self.source(RUNTIME + "DojoReset.cpp",
                    "#if DOJO_TRAINING_BUILD\n#define DOJO_HAS_PLAN 1\n#endif\n#if DOJO_HAS_PLAN\n#endif\n", ON[:1])
        self.assertEqual(self.run_it()[0], 0)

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

    def test_the_floors_are_what_the_rules_find_today(self):
        modules = ROOT / "modules"
        entries = {}
        for path in [*modules.glob("mod-dojo/src/**/*.cpp"), *modules.glob("mod-leeroy/src/**/*.cpp")]:
            on = ON if path.parent.name == "Runtime" else ON[1:2] if path.name == "HazardJob.cpp" else \
                ON[2:] if path.name == "OfflineRaidJob.cpp" else []
            entries[path] = {"directory": ".", "file": path.as_posix(), "command": shlex.join(["cc", *on, "-c", "x"])}
        for name in dojo_syntax.series_files(ROOT / "patches" / "dojo" / "mod-playerbots"):
            entries[modules / "mod-playerbots" / name] = {"directory": ".", "file": name, "command": "cc -c x"}
        chosen = dojo_syntax.choose(ROOT, entries, ROOT / "patches" / "dojo" / "mod-playerbots")
        for name, floor in dojo_syntax.FLOORS.items():
            with self.subTest(rule=name):
                self.assertGreaterEqual(len(chosen[name]), floor)
        self.assertGreaterEqual(sum(dojo_syntax.FLOORS.values()), 35)
        self.assertEqual(dojo_syntax.problems(ROOT, entries, chosen), [])


class Workflow(unittest.TestCase):
    TEXT = (ROOT / ".github" / "workflows" / "build.yml").read_text(encoding="utf-8")

    def step(self, name):
        found = re.search(rf"^      - name: {re.escape(name)}\n(.*?)(?=^      - |^      #|\Z)", self.TEXT, re.M | re.S)
        self.assertIsNotNone(found, name)
        return found[1]

    def test_it_runs_on_the_dojos_own_core_even_when_the_build_failed(self):
        configure = self.step("Configure the dojo's training build")
        for text in ("patches/dojo/mod-playerbots/*.patch", "-DAC_ENABLE_DOJO=ON", "-DAC_DOJO_RAID_ACCEPTANCE=ON",
                     "-DAC_DOJO_OFFLINE_ACCEPTANCE=ON", "-DCMAKE_EXPORT_COMPILE_COMMANDS=ON", "mod-ollama-chat",
                     "mod-transmog", "!cancelled() && steps.configure.outcome == 'success'"):
            self.assertIn(text, configure)
        self.assertIn("id: configure\n", self.step("Configure"))
        check = self.step("Check the dojo's training code for compile errors")
        self.assertIn("scripts/ci/dojo_syntax.py core build-dojo leeroy/patches/dojo/mod-playerbots", check)
        self.assertIn("!cancelled() && steps.dojo.outcome == 'success'", check)

    def test_it_comes_after_what_it_changes_and_before_the_cache_is_saved(self):
        names = re.findall(r"^      - name: (.*)$", self.TEXT, re.M)
        order = ["Build", "Build and run the dungeon-clear tests", "Configure the dojo's training build",
                 "Check the dojo's training code for compile errors", "ccache stats", "Save ccache"]
        self.assertEqual([n for n in names if n in order], order)

    def test_a_change_to_the_check_runs_it(self):
        self.assertEqual(self.TEXT.count("'scripts/ci/dojo_syntax.py'"), 2)


if __name__ == "__main__":
    unittest.main()
