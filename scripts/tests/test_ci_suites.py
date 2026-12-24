#!/usr/bin/env python3
"""scripts/ci/suites.py: the decision, the record of what a suite read, the table against this repository, and the
workflow that uses them. Temporary repositories only; no network."""
import ast
import functools
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "ci"))
import suites  # noqa: E402

ALL = set(suites.SUITES)
WORKFLOW = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
TRACKED = suites.tracked(ROOT)


def needed(*paths, status="M"):
    return set(suites.needed({p: status for p in paths}))


def git(repo, *args):
    who = ["-c", "user.name=t", "-c", "user.email=t@invalid", "-c", "commit.gpgsign=false", "-c", "core.autocrlf=false"]
    return subprocess.run(["git", "-C", str(repo), *who, *args], check=True, capture_output=True, text=True).stdout


def write(repo, files):
    for name, text in files.items():
        path = repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")


class Needed(unittest.TestCase):
    def test_a_change_runs_the_suites_that_read_it(self):
        native = {"leeroy-tests", "mind", "console-e2e", "voice-rehearsal", "dojo", "dojo-microsim"}
        for paths, want in (
                (["mind/leeroy_mind/talk/pipeline.py"], {"mind", "console-e2e", "voice-rehearsal"}),
                (["voice/leeroy_voice/config.py"], {"voice", "voice-rehearsal"}),
                (["dojo/leeroy_dojo/scenario.py", "modules/mod-dojo/src/Lib/DojoTott.h"],
                 {"dojo-tests", "dojo", "dojo-microsim"}),
                (["dojo/scenarios/frost_mirror_small_v1.json"], {"dojo-tests", "dojo", "dojo-microsim"}),
                # The fake bridge accepts only the command types mod-leeroy's source registers.
                (["modules/mod-leeroy/src/Lib/LeeroyProtocol.cpp"], native),
                (["modules/mod-leeroy/conf/leeroy_places.csv.dist"], native),
                (["modules/mod-leeroy/tests/TestOwnerSay.cpp"], {"leeroy-tests", "mind", "dojo", "dojo-microsim"}),
                (["modules/mod-leeroy/data/sql/db-world/leeroy_level90_data.sql"],
                 {"leeroy-tests", "dojo", "dojo-microsim"}),
                (["patches/mod-playerbots/0002-list-pool.patch"], {"mind", "dojo", "dojo-microsim"}),
                (["patches/mod-dungeon-clear/0001-toc.patch"], {"dojo", "dojo-microsim"}),
                (["patches/mod-playerbots/tests/TottRules.cpp"], set()),
                # The C++ tests write these lines and the dojo's own tests read them.
                (["modules/mod-dojo/tests/fixtures/tjs_lines.jsonl"], {"dojo-tests", "dojo", "dojo-microsim"}),
                (["README.md", "references.bib", "scripts/ac-backup.sh"], set())):
            with self.subTest(paths=paths):
                self.assertEqual(needed(*paths), want)

    def test_an_unknown_path_runs_everything(self):
        for path in ("new-thing/a.py", "Makefile", "modules/mod-new/src/a.cpp", "patches/mod-new/0001-a.patch"):
            with self.subTest(path=path):
                self.assertEqual(needed("README.md", path), ALL)

    def test_the_workflow_the_table_and_shared_fixtures_run_everything(self):
        for path in (".github/workflows/ci.yml", ".github/workflows/build.yml", "scripts/ci/suites.py",
                     "scripts/tests/test_ci_suites.py", "modules/mod-leeroy/tests/fixtures/bridge_protocol.jsonl",
                     "voice/tests/fixtures/wire_golden.json", "selfie/tests/fixtures/protocol_golden.json",
                     "mind/tests/fixtures/roster.tsv", "mind/tests/conftest.py", "mind/tests/voice/conftest.py",
                     "voice/tests/conftest.py"):
            with self.subTest(path=path):
                self.assertEqual(needed(path), ALL)

    def test_a_file_a_suite_only_looks_for_runs_it_when_it_comes_or_goes(self):
        # The console guide's links must name files that exist.
        for path in ("dojo/README.md", "scripts/ac-release.sh"):
            with self.subTest(path=path):
                self.assertNotIn("mind", needed(path))
                self.assertIn("mind", needed(path, status="D"))
                self.assertIn("mind", needed(path, status="A"))


class Plan(unittest.TestCase):
    """The first job's decision, over a merge commit as GitHub checks one out."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.repo = Path(tmp.name) / "repo"
        self.repo.mkdir()
        git(self.repo, "init", "-q", "-b", "main")
        write(self.repo, {"README.md": "a\n", "voice/a b.py": "a\n", "mind/old.py": "text to follow\n" * 9})
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-qm", "base")

    def merge(self, change):
        """`change` on a branch, then main moved on by a voice change, then the merge of the two checked out."""
        git(self.repo, "switch", "-qc", "topic")
        change()
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-qm", "topic")
        git(self.repo, "switch", "-q", "main")
        write(self.repo, {"voice/main.py": "main\n"})
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-qm", "main moves")
        git(self.repo, "merge", "-q", "--no-ff", "-m", "merge", "topic")

    def skipped(self, event="pull_request", base="main", labels=()):
        payload = {"pull_request": {"base": {"ref": base}, "labels": [{"name": n} for n in labels]}}
        return set(suites.plan(self.repo, event, payload if event == "pull_request" else {})[0])

    def test_only_the_pull_requests_own_changes_count(self):
        self.merge(lambda: write(self.repo, {"dojo/leeroy_dojo/a.py": "a\n"}))
        self.assertEqual(self.skipped(), ALL - {"dojo", "dojo-microsim"})

    def test_a_rename_counts_on_both_sides(self):
        self.merge(lambda: git(self.repo, "mv", "mind/old.py", "README.old.md"))
        self.assertEqual(self.skipped(), set())  # README.old.md is unknown
        self.assertEqual(suites.changes(self.repo), {"README.old.md": "A", "mind/old.py": "D"})

    def test_a_name_with_spaces_or_other_letters_is_read_whole(self):
        self.merge(lambda: write(self.repo, {"voice/a b.py": "b\n", "voice/\u00e9.py": "b\n"}))
        self.assertEqual(suites.changes(self.repo), {"voice/a b.py": "M", "voice/\u00e9.py": "A"})
        self.assertEqual(self.skipped(), ALL - {"voice", "voice-rehearsal"})

    def test_everything_runs_without_a_pull_request_to_main(self):
        self.merge(lambda: write(self.repo, {"README.md": "b\n"}))
        self.assertEqual(self.skipped(), ALL)
        self.assertEqual(self.skipped(event="push"), set())
        # Its checks stay when it is pointed at main later, so they must cover its base's changes too.
        self.assertEqual(self.skipped(base="claude/other"), set())

    def test_the_label_runs_everything(self):
        self.merge(lambda: write(self.repo, {"README.md": "b\n"}))
        self.assertEqual(self.skipped(labels=["bug"]), ALL)
        self.assertEqual(self.skipped(labels=["bug", "full-ci"]), set())

    def test_a_checkout_that_is_no_merge_runs_everything(self):
        self.assertEqual(self.skipped(), set())

    def test_the_command_writes_the_output_the_jobs_read(self):
        self.merge(lambda: write(self.repo, {"dojo/leeroy_dojo/a.py": "a\n"}))
        event, out, summary = (self.repo.parent / n for n in ("event.json", "out", "summary"))
        event.write_text(json.dumps({"pull_request": {"base": {"ref": "main"}, "labels": []}}), encoding="utf-8")
        env = dict(os.environ, GITHUB_EVENT_NAME="pull_request", GITHUB_EVENT_PATH=str(event), GITHUB_OUTPUT=str(out),
                   GITHUB_STEP_SUMMARY=str(summary))
        done = subprocess.run([sys.executable, suites.__file__, "plan"], cwd=self.repo, env=env, capture_output=True,
                              text=True)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertRegex(out.read_text(encoding="utf-8"), r"\Askip=(\[[\w-]+\])+\n\Z")
        self.assertIn("[mind]", out.read_text(encoding="utf-8"))
        self.assertNotIn("[dojo]", out.read_text(encoding="utf-8"))
        self.assertIn("dojo/leeroy_dojo/a.py", summary.read_text(encoding="utf-8"))


class Reads(unittest.TestCase):
    """What a suite read, by each tracked file's access time."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.repo = Path(tmp.name)
        git(self.repo, "init", "-q", "-b", "main")
        write(self.repo, {"voice/a.py": "a", "dojo/README.md": "a", "dojo/a.py": "a", "scripts/ac-mind.py": "a",
                          "patches/mod-dungeon-clear/0001-a.patch": "a", "elsewhere/a": "a",
                          "patches/mod-dungeon-clear/tests/a.cpp": "a",
                          "modules/mod-dojo/tests/fixtures/a.jsonl": "a"})
        for path in self.repo.rglob("*"):  # older than the index, or git reads a file again to be sure of it
            if path.is_file() and ".git" not in path.parts:
                os.utime(path, (10**9, 10**9))
        git(self.repo, "add", "-A")
        suites.mark(self.repo)

    def read(self, *names):
        for name in names:
            path = self.repo / name
            os.utime(path, ns=(suites.UNREAD_NS + 10**9, path.stat().st_mtime_ns))

    def test_nothing_read_is_nothing_missing(self):
        self.assertEqual(suites.missing(self.repo, "mind"), [])

    def test_a_file_whose_change_would_not_run_the_suite_is_named(self):
        self.read("voice/a.py", "dojo/README.md", "scripts/ac-mind.py")
        self.assertEqual(suites.missing(self.repo, "voice"), ["dojo/README.md", "scripts/ac-mind.py"])
        # The mind only looks for dojo/README.md; reading it needs an entry of its own.
        self.assertEqual(suites.missing(self.repo, "mind"), ["dojo/README.md", "voice/a.py"])

    def test_only_the_dojos_suites_may_read_mod_dojos_fixtures(self):
        """A change there runs no other suite, so one that starts to read them must fail until the table names it."""
        self.read("modules/mod-dojo/tests/fixtures/a.jsonl")
        for suite in ALL - {"dojo-tests", "dojo", "dojo-microsim"}:
            with self.subTest(suite=suite):
                self.assertEqual(suites.missing(self.repo, suite), ["modules/mod-dojo/tests/fixtures/a.jsonl"])
        for suite in ("dojo-tests", "dojo", "dojo-microsim"):
            with self.subTest(suite=suite):
                self.assertEqual(suites.missing(self.repo, suite), [])

    def test_an_unknown_file_is_covered_since_it_runs_everything(self):
        self.read("elsewhere/a", "elsewhere")
        self.assertEqual(suites.missing(self.repo, "voice"), [])

    def test_a_listed_folder_needs_an_entry_that_reaches_into_it(self):
        self.read(".", "patches", "patches/mod-dungeon-clear", "patches/mod-dungeon-clear/tests", "scripts")
        self.assertEqual(suites.missing(self.repo, "mind"),
                         ["patches/mod-dungeon-clear/", "patches/mod-dungeon-clear/tests/"])
        self.assertEqual(suites.missing(self.repo, "dojo"), [])

    def test_a_real_read_shows(self):
        (self.repo / "dojo/a.py").read_bytes()
        list((self.repo / "patches" / "mod-dungeon-clear").iterdir())
        self.assertEqual(suites.missing(self.repo, "voice"), ["dojo/a.py", "patches/mod-dungeon-clear/"])
        self.assertTrue(suites.records_reads(self.repo))

    def test_git_status_reads_no_file(self):
        git(self.repo, "commit", "-qm", "all")
        suites.mark(self.repo)
        git(self.repo, "status", "--porcelain", "--untracked-files=no")
        self.assertEqual([p for p in suites.missing(self.repo, "voice") if not p.endswith("/")], [])


@functools.cache
def paths_named(file):
    """The tracked files and folders outside its own top folder that a Python file names: a path joined with /, up to
    its first part that is not a plain string, or one string with a / in it. A root file, or a path built another way,
    is not seen here: the read record in each job covers those."""
    text, own = (ROOT / file).read_text(encoding="utf-8"), file.split("/")[0]
    if not any(quote + top in text for top in {f.split("/")[0] for f in FOLDERS} - {"", own} for quote in "\"'"):
        return set()
    out, nodes = set(), [ast.parse(text)]
    while nodes:
        node = nodes.pop()
        joined = isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div)
        chain = []
        while isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
            chain.insert(0, node.right)
            node = node.left
        parts = []
        for part in chain or [node]:
            if not isinstance(part, ast.Constant) or not isinstance(part.value, str):
                break
            parts.append(part.value)
        name = "/".join(parts).strip("/")
        if name in FOLDERS and (joined or "/" in name) or name in FILES and "/" in name:
            if name and name.split("/")[0] != own:
                out.add(name)
        nodes += [node, *chain] if joined else ast.iter_child_nodes(node)
    return out


FILES = set(TRACKED)
FOLDERS = set(suites.folders(TRACKED))


@functools.cache
def covered(suite, name):
    """Whether a change to the file `name`, or to some file in the folder `name`, runs the suite."""
    return any(suite in needed(f, status="D") for f in ([name] if name in FILES else TRACKED)
               if f == name or f.startswith(name + "/"))


class Table(unittest.TestCase):
    def test_every_pattern_names_something(self):
        for pattern in [*suites.EVERYTHING, *suites.NOBODY, *(p for reads, looks in suites.SUITES.values()
                                                              for p in (*reads, *looks))]:
            with self.subTest(pattern=pattern):
                self.assertTrue(any(suites.match(pattern, f) for f in TRACKED), "a stale entry, or a typo")

    def test_the_table_covers_every_path_the_suites_name(self):
        own = {"mind": ["mind/"], "console-e2e": ["mind/leeroy_mind/", "mind/tests/console/e2e/"],
               "voice-rehearsal": ["mind/leeroy_mind/", "voice/"], "voice": ["voice/leeroy_voice/", "voice/tests/"],
               "selfie": ["selfie/"], "dojo": ["dojo/"], "dojo-microsim": ["dojo/"],
               "leeroy-tests": ["modules/mod-leeroy/"]}
        elsewhere = {("mind/tests/console/test_native_switches.py", "config/modules")}  # in a temporary folder
        seen = 0
        for suite, places in own.items():
            for file in TRACKED:
                if not file.startswith(tuple(places)) or not file.endswith(".py"):
                    continue
                for name in paths_named(file):
                    if (file, name) in elsewhere:
                        continue
                    seen += 1
                    with self.subTest(suite=suite, file=file, names=name):
                        self.assertTrue(covered(suite, name), f"add {name} to {suite} in scripts/ci/suites.py")
        self.assertGreater(seen, 50)

    def test_the_table_covers_every_relative_path_out_of_a_suite(self):
        """../ in the C++ tests, CMake lists, Lua and the console's JavaScript."""
        own = {"leeroy-tests": "modules/mod-leeroy/", "dojo-tests": "modules/mod-dojo/", "mind": "mind/",
               "console-e2e": "mind/"}
        for suite, folder in own.items():
            for file in TRACKED:
                if not file.startswith(folder) or not file.endswith((".cpp", ".h", ".txt", ".lua", ".mjs", ".js")):
                    continue
                text = (ROOT / file).read_text(encoding="utf-8", errors="replace")
                for up in re.findall(r"(?:\.\./)+[\w./-]*", text):
                    name = os.path.normpath(os.path.join(os.path.dirname(file), up)).replace(os.sep, "/")
                    if name.startswith(folder) or name not in FILES | FOLDERS or name + "/" == folder:
                        continue
                    with self.subTest(suite=suite, file=file, names=name):
                        self.assertTrue(covered(suite, name), f"add {name} to {suite} in scripts/ci/suites.py")

    def test_the_mind_suite_runs_when_a_file_its_console_guide_links_goes(self):
        console = "mind/leeroy_mind/console"
        for doc in ("README.md", "RELEASE.md"):
            for link in re.findall(r"\]\((\.\./[^)#]+)", (ROOT / console / doc).read_text(encoding="utf-8")):
                name = os.path.normpath(f"{console}/{link}").replace(os.sep, "/")
                with self.subTest(doc=doc, link=link):
                    self.assertIn("mind", needed(name, status="D"))


def jobs():
    """Each job's text in ci.yml, by name."""
    found = re.split(r"(?m)^  ([\w-]+):\n", WORKFLOW.split("\njobs:\n", 1)[1])
    return dict(zip(found[1::2], found[2::2]))


class Workflow(unittest.TestCase):
    def test_each_suite_runs_unless_the_plan_names_it(self):
        """`needs` alone would skip a suite when the plan fails, and GitHub counts a skipped required check as
        passed: without a plan everything must run."""
        for suite in suites.SUITES:
            with self.subTest(suite=suite):
                self.assertIn(f"    needs: plan\n    if: ${{{{ !cancelled() && !contains(needs.plan.outputs.skip, "
                              f"'[{suite}]') }}}}\n", jobs()[suite])

    def test_the_bases_copy_of_the_table_decides(self):
        self.assertIn('git show "HEAD^1:$script" >', jobs()["plan"])
        self.assertIn("fetch-depth: 2\n", jobs()["plan"])

    def test_each_suite_checks_what_it_read(self):
        for suite in suites.SUITES:
            with self.subTest(suite=suite):
                text = jobs()[suite]
                self.assertRegex(text, rf"(?s)scripts/ci/suites\.py mark\n.*scripts/ci/suites\.py check {suite}\n")

    def test_the_other_jobs_always_run(self):
        others = set(jobs()) - ALL
        self.assertEqual(others, {"plan", "shellcheck", "secrets", "main-red"})
        for job in ("plan", "shellcheck", "secrets"):
            self.assertNotRegex(jobs()[job], r"(?m)^    (if|needs):")

    def test_a_push_to_main_runs_and_no_run_is_cancelled(self):
        self.assertIn("  push:\n    branches: [main]\n", WORKFLOW)
        # The default types, and the label that asks for everything.
        self.assertIn("types: [opened, synchronize, reopened, labeled]\n", WORKFLOW)
        self.assertNotRegex(WORKFLOW, r"(?m)^\s*(concurrency|cancel-in-progress):")

    def test_a_failure_on_main_opens_an_issue_and_a_run_a_person_cancels_does_not(self):
        """The condition itself, worked out in Python. A job that reaches its timeout-minutes ends as cancelled in a run
        that nobody cancelled, so cancelled() stays false and the job's result has to be the reason."""
        text = jobs()["main-red"]
        condition = re.search(r"(?s)    if: >-\n      \$\{\{ (.*?) \}\}\n", text)[1]
        for github, python in (("needs.*.result", "results"), ("github.event_name", "event"), ("&&", " and "),
                               ("||", " or "), ("!cancelled()", "(not cancelled())")):
            condition = condition.replace(github, python)
        condition = " ".join(condition.split())
        for event, by_a_person, results, opens in (
                ("push", False, ["success", "success"], False),
                ("push", False, ["success", "failure"], True),
                ("push", False, ["success", "cancelled"], True),  # it timed out
                ("push", False, ["success", "skipped"], True),
                ("push", True, ["success", "cancelled"], False),
                ("push", True, ["failure", "cancelled", "skipped"], False),
                ("pull_request", False, ["success", "failure", "skipped"], False)):
            with self.subTest(event=event, by_a_person=by_a_person, results=results):
                names = {"event": event, "results": results, "contains": lambda many, one: one in many,
                         "cancelled": lambda: by_a_person, "always": lambda: True}
                self.assertEqual(eval(condition, {"__builtins__": {}}, names), opens)
        self.assertIn("issues: write", text)
        needs = re.search(r"(?s)    needs: \[(.*?)\]", text)[1]
        self.assertEqual(set(re.split(r"[,\s]+", needs.strip())), set(jobs()) - {"main-red"})


if __name__ == "__main__":
    unittest.main()
