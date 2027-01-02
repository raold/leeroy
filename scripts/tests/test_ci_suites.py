#!/usr/bin/env python3
"""scripts/ci/suites.py: the decision, the record of what a suite read, the table against this repository, and the
workflow that uses them. scripts/ci/main_red.py: what it says about main. Temporary repositories only; no network."""
import ast
from collections import Counter
import contextlib
from datetime import datetime, timedelta, timezone
import functools
import io
import itertools
import json
import os
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "ci"))
import main_red  # noqa: E402
import suites  # noqa: E402

ALL = set(suites.SUITES)
RELEASE = {"release-tests", "release-checks", "release-sets"}  # the tests of the release scripts, in three jobs
ON_A_RUNNER = {"GITHUB_ACTIONS": "true"}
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
                 {"dojo-tests", "dojo", "dojo-microsim", *RELEASE}),  # the release asks the dojo's own judge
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
                (["scripts/ac-backup.sh"], RELEASE), (["scripts/release_checks/gate.py"], {"mind", *RELEASE}),
                (["README.md", "references.bib"], set())):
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

    def test_a_path_a_suite_wants_absent_runs_it_when_it_comes(self):
        # dojo/tests/test_module.py: the dojo's own series never lands in the playerbots one.
        for path in ("patches/mod-playerbots/dojo/README.md", "patches/mod-playerbots/dojo"):
            with self.subTest(path=path):
                self.assertEqual(needed(path, status="A"), {"dojo", "dojo-microsim"})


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
        self.assertEqual(self.skipped(), ALL - {"dojo", "dojo-microsim", *RELEASE})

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

    def test_a_pull_request_without_a_change_runs_everything(self):
        """Its content reached main another way. The suites it would have needed are not known any more."""
        for branch in ("topic", "main"):
            git(self.repo, "switch", "-q", *(["-c"] if branch == "topic" else []), branch)
            write(self.repo, {"README.md": "b\n"})
            git(self.repo, "commit", "-qam", branch)
        git(self.repo, "merge", "-q", "--no-ff", "-m", "merge", "topic")
        self.assertEqual(suites.changes(self.repo), {})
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
        with mock.patch.dict(os.environ, ON_A_RUNNER):
            suites.mark(self.repo)

    def command(self, *argv):
        said = io.StringIO()
        with contextlib.chdir(self.repo), contextlib.redirect_stdout(said):
            return suites.main(list(argv)), said.getvalue()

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

    def test_the_commands_fail_on_a_read_the_table_lacks(self):
        self.assertEqual(self.command("mark"), (0, ""))
        self.assertEqual(self.command("check", "voice"), (0, ""))
        (self.repo / "dojo/a.py").read_bytes()
        code, said = self.command("check", "voice")
        self.assertEqual(code, 1)
        self.assertIn("voice read dojo/a.py", said)

    def test_mark_fails_where_a_read_leaves_no_trace(self):
        with mock.patch.object(suites.Path, "read_bytes", lambda path: b""):
            self.assertFalse(suites.records_reads(self.repo))
            self.assertEqual(self.command("mark")[0], 1)

    def test_mark_leaves_the_repositorys_config_alone_outside_a_runner(self):
        """A worktree here shares its config with the live checkout."""
        git(self.repo, "config", "--unset", "core.trustctime")
        for environ, value in (({"GITHUB_ACTIONS": ""}, "\n"), (ON_A_RUNNER, "false\n")):
            with self.subTest(environ=environ), mock.patch.dict(os.environ, environ):
                suites.mark(self.repo)
                self.assertEqual(git(self.repo, "config", "--default", "", "--get", "core.trustctime"), value)

    def test_git_status_reads_no_file(self):
        git(self.repo, "commit", "-qm", "all")
        with mock.patch.dict(os.environ, ON_A_RUNNER):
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


ASKS = re.compile(r"\b(exists|lexists|is_file|is_dir|isfile|isdir)\(")


def asked_for(file, text):
    """The paths of this repository that a Python file asks about with exists(), is_file() and the like, each with the
    lines that ask. A name stands for every value the file gives it. A part that is not plain text shows as `?`. Not
    seen: a path that starts from an argument or an imported name."""
    top, given, out = PurePosixPath("/repo"), {}, {}
    if "__file__" not in text or not ASKS.search(text):
        return out

    def called(call):
        return getattr(call.func, "attr", getattr(call.func, "id", ""))

    def joined(first, rest, seen):
        paths = values(first, seen)
        for part in rest:
            paths = {PurePosixPath(p) / v for p in paths for v in values(part, seen) or {"?"}}
        return paths

    def values(node, seen=()):
        """What an expression can be: strings, and paths where the source has a path."""
        name = getattr(node, "id", None)
        if isinstance(node, ast.Attribute) and getattr(node.value, "id", None) in ("self", "cls"):
            name = node.attr
        if name == "__file__":
            return {top / file}
        if name:
            return {v for value in given.get(name, []) if name not in seen for v in values(value, (*seen, name))}
        if isinstance(node, ast.Constant):
            return {node.value} if isinstance(node.value, str) else set()
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
            return joined(node.left, [node.right], seen)
        if isinstance(node, ast.Attribute) and node.attr == "parent":
            return {PurePosixPath(v).parent for v in values(node.value, seen)}
        if (isinstance(node, ast.Subscript) and getattr(node.value, "attr", "") == "parents"
                and isinstance(node.slice, ast.Constant)):
            ups = [PurePosixPath(v).parents for v in values(node.value.value, seen)]
            return {up[node.slice.value] for up in ups if node.slice.value < len(up)}
        if isinstance(node, ast.Call):
            if called(node) in ("resolve", "absolute") and isinstance(node.func, ast.Attribute):
                return values(node.func.value, seen)
            if called(node) == "joinpath":
                return joined(node.func.value, node.args, seen)
            if called(node) in ("Path", "str", "join", "abspath", "realpath") and node.args:
                return joined(node.args[0], node.args[1:], seen)
            if called(node) == "dirname":
                return {PurePosixPath(v).parent for v in values(node.args[0], seen)}
        return set()

    nodes = list(ast.walk(ast.parse(text)))
    for node in nodes:
        if isinstance(node, (ast.Assign, ast.AnnAssign, ast.NamedExpr)) and node.value:
            for target in node.targets if isinstance(node, ast.Assign) else [node.target]:
                given.setdefault(getattr(target, "id", getattr(target, "attr", "")), []).append(node.value)
        elif isinstance(node, (ast.For, ast.comprehension)) and isinstance(node.iter, (ast.Tuple, ast.List, ast.Set)):
            given.setdefault(getattr(node.target, "id", ""), []).extend(node.iter.elts)
    for node in nodes:
        if isinstance(node, ast.Call) and ASKS.match(called(node) + "("):
            asked = node.args[0] if node.args else getattr(node.func, "value", None)
            for value in values(asked) if asked else ():
                path = PurePosixPath(os.path.normpath(value).replace(os.sep, "/"))
                if path.is_relative_to(top):
                    out.setdefault(str(path.relative_to(top)), set()).add(node.lineno)
    return out


# Where each suite's Python is.
OWN = {"mind": ["mind/"], "console-e2e": ["mind/leeroy_mind/", "mind/tests/console/e2e/"],
       "voice-rehearsal": ["mind/leeroy_mind/", "voice/"], "voice": ["voice/leeroy_voice/", "voice/tests/"],
       "selfie": ["selfie/"], "picker": ["picker/"], "dojo": ["dojo/"], "dojo-microsim": ["dojo/"],
       "leeroy-tests": ["modules/mod-leeroy/"], "dojo-tests": ["modules/mod-dojo/"]}


class Narrowed(unittest.TestCase):
    """`plan` judges a pull request by the base's table, so a table that lost a path would show nowhere: it is named."""

    def narrowed(self, *changes):
        text = Path(suites.__file__).read_text(encoding="utf-8")
        for old, new in changes:
            self.assertEqual(text.count(old), 1, old)
            text = text.replace(old, new)
        with tempfile.TemporaryDirectory() as tmp:
            table = Path(tmp) / "suites.py"
            table.write_text(text, encoding="utf-8")
            done = subprocess.run([sys.executable, suites.__file__, "narrowed", str(table)], cwd=ROOT, text=True,
                                  capture_output=True)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout

    def test_a_table_that_lost_nothing_says_nothing(self):
        self.assertEqual(self.narrowed(), "")
        self.assertEqual(self.narrowed(('"voice": (["voice/**"]', '"voice": (["voice/**", "dojo/**"]')), "")

    def test_a_lost_path_is_named_with_its_suite(self):
        said = self.narrowed(('"voice-rehearsal": ([*MIND, "voice/**"]', '"voice-rehearsal": (MIND'))
        self.assertRegex(said, r"(?m)^::warning file=scripts/ci/suites\.py::voice-rehearsal .*voice/")
        self.assertIn("\nvoice/leeroy_voice/config.py\n", said)
        self.assertNotIn("mind/", said)

    def test_a_lost_entry_shows_although_no_file_has_that_name(self):
        said = self.narrowed(('"patches/mod-playerbots/dojo**"', ""))
        self.assertRegex(said, r"(?m)^::warning .*::dojo .*patches/mod-playerbots/dojo")
        self.assertRegex(said, r"(?m)^::warning .*::dojo-microsim ")

    def test_a_rewrite_that_cannot_be_compared_still_passes(self):
        """`plan` is a required check: failing here would keep the rewrite from ever merging."""
        for broken in ("\nTABLE = {", "\nsys.exit(3)\nSUITES = {", "\nraise OSError\nSUITES = {", "\nSUITES = {{"):
            with self.subTest(broken=broken):
                self.assertIn("::could not compare", self.narrowed(("\nSUITES = {", broken)))


class Table(unittest.TestCase):
    def test_a_question_whether_a_path_exists_is_found_in_every_spelling(self):
        root = "REPO = Path(__file__).resolve().parents[2]\n"
        for text, lines in (
                (root + 'assert not (REPO / "config" / "x.conf").exists()', {2}),
                (root + 'OLD = REPO / "config"\nNEW = OLD / "x.conf"\nassert not NEW.is_file()', {4}),
                (root + 'assert not os.path.exists(REPO / "config" / "x.conf")', {2}),
                ('assert not os.path.isfile(os.path.join(os.path.dirname(__file__), "../..", "config/x.conf"))', {1}),
                (root + 'class T:\n    AT = REPO / "config"\n    def test(self):\n'
                        '        self.assertFalse(self.AT.joinpath("x.conf").is_dir())', {5}),
                (root + 'for name in ("x.conf",):\n    assert (REPO / "config" / name).exists() is False', {3}),
                # The same path twice in one file.
                (root + 'assert not (REPO / "config/x.conf").exists()\nassert not (REPO / "config/x.conf").exists()',
                 {2, 3})):
            with self.subTest(text=text):
                self.assertEqual(asked_for("dojo/tests/test_a.py", text), {"config/x.conf": lines})
        for text in ('assert not (tmp_path / "config" / "x.conf").exists()',
                     'assert not Path("/config/x.conf").exists()',
                     root + 'def test(where):\n    assert not (where / "config" / "x.conf").exists()'):
            with self.subTest(text=text):
                self.assertEqual(asked_for("dojo/tests/test_a.py", text), {})
        self.assertEqual(asked_for("dojo/tests/test_a.py", root + 'assert not (REPO / "config" / name()).exists()'),
                         {"config/?": {2}})

    def test_a_path_that_is_asked_for_and_absent_runs_the_suite_when_it_comes(self):
        """No read shows such a question, so the path has to be in the table by hand: among those a suite looks for."""
        absent = set()
        for file in TRACKED:
            if not file.endswith(".py") or not file.startswith(
                    ("mind/", "voice/", "selfie/", "picker/", "dojo/", "modules/")):
                continue
            for name, lines in asked_for(file, (ROOT / file).read_text(encoding="utf-8")).items():
                if name in FILES | FOLDERS or ".venv" in name.split("/"):  # a virtual environment is never committed
                    continue
                absent.add(name)
                for suite, places in OWN.items():
                    for new in (name, f"{name}/a") if file.startswith(tuple(places)) else ():
                        with self.subTest(suite=suite, file=file, lines=lines, asks_for=new):
                            self.assertIn(suite, needed(new, status="A"))
        self.assertIn("patches/mod-playerbots/dojo", absent)

    def test_every_pattern_names_something(self):
        for pattern in [*suites.EVERYTHING, *suites.NOBODY, *(p for reads, looks in suites.SUITES.values()
                                                              for p in (*reads, *looks))]:
            with self.subTest(pattern=pattern):
                self.assertEqual(any(suites.match(pattern, f) for f in TRACKED), pattern not in suites.DOJO_ABSENT,
                                 "a stale entry, or a typo")

    def test_the_table_covers_every_path_the_suites_name(self):
        elsewhere = {("mind/tests/console/test_native_switches.py", "config/modules")}  # in a temporary folder
        seen = 0
        for suite, places in OWN.items():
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


class Passed(unittest.TestCase):
    """The release jobs are no required checks. One that is fails for them, by this command."""
    JOBS = "release-tests", "release-checks", "release-sets"
    ALL_THREE = "[release-tests][release-checks][release-sets]"

    def passes(self, needs):
        with mock.patch.dict(os.environ, NEEDS=json.dumps(needs)), contextlib.redirect_stdout(io.StringIO()) as out:
            code = suites.main(["passed", *self.JOBS])
        self.assertIn(code, (0, 1), "it gave no answer")
        self.assertEqual("::error::" in out.getvalue(), code == 1)
        return code == 0

    def test_each_of_them_passed_or_a_plan_that_ended_well_left_it_out(self):
        """Every combination of what GitHub may say, and of what it never should."""
        def some(jobs):
            return [part for n in range(len(jobs) + 1) for part in itertools.combinations(jobs, n)]
        results = ("success", "failure", "cancelled", "skipped", "", "another", None)
        skips = {"".join(f"[{job}]" for job in left_out): left_out for left_out in some(self.JOBS)}
        self.assertIn(self.ALL_THREE, skips)
        fine = {said for said in itertools.product(results, [*skips, "[mind]", None], *[results] * 3) if self.passes({
            "plan": {"result": said[0], "outputs": {"skip": said[1]}},
            **{job: {"result": result, "outputs": {}} for job, result in zip(self.JOBS, said[2:])}})}
        self.assertEqual(fine, {("success", skip, *("skipped" if job in skipped else "success" for job in self.JOBS))
                                for skip, left_out in {**skips, "[mind]": (), None: ()}.items()
                                for skipped in some(left_out)})

    def test_a_job_that_is_missing_has_not_passed(self):
        whole = {"plan": {"result": "success", "outputs": {"skip": self.ALL_THREE}},
                 **{job: {"result": "success"} for job in self.JOBS}}
        self.assertTrue(self.passes(whole))
        for job in whole:
            with self.subTest(job=job):
                self.assertFalse(self.passes({name: said for name, said in whole.items() if name != job}))
        whole["plan"] = {"result": "success", "outputs": {}}  # it wrote no list
        self.assertTrue(self.passes(whole))
        for job in self.JOBS:
            with self.subTest(skipped=job):
                self.assertFalse(self.passes({**whole, job: {"result": "skipped"}}))

    def test_it_answers_only_for_suites(self):
        with mock.patch.dict(os.environ, NEEDS="{}"), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(suites.main(["passed"]), 2)
            self.assertEqual(suites.main(["passed", "release-test"]), 2)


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

    def test_a_pull_request_that_narrows_the_table_is_told_by_the_bases_copy(self):
        self.assertIn('python3 "$RUNNER_TEMP/suites.py" narrowed scripts/ci/suites.py', jobs()["plan"])

    def test_each_suite_marks_then_tests_then_checks_last(self):
        """Both steps stand alone, without an `if`, `continue-on-error` or `||`. No test runs before the first or after
        the second."""
        tests = re.compile(r"pytest|unittest|py_compile|cmake|_tests\b|lua5\.1 modules|run_rehearsal|leeroy_dojo|"
                           r"scripts/tests/")
        for suite in suites.SUITES:
            with self.subTest(suite=suite):
                text = re.sub(r"(?m)^ *#.*\n", "", jobs()[suite]).split("    steps:\n", 1)[1]
                steps = [step.strip() for step in re.split(r"(?m)^      - ", text)[1:]]
                mark, check = (i for i, step in enumerate(steps) if "suites.py" in step)
                self.assertRegex(steps[mark], r"\Arun: python3? (\.\./)?scripts/ci/suites\.py mark\Z")
                self.assertRegex(steps[check], rf"\Arun: python3? (\.\./)?scripts/ci/suites\.py check {suite}\Z")
                self.assertFalse([step for step in steps[:mark] if tests.search(step)])
                self.assertTrue([step for step in steps[mark:check] if tests.search(step)])
                self.assertFalse([step for step in steps[check + 1:] if "run:" in step])

    def test_the_other_jobs_always_run(self):
        others = set(jobs()) - ALL
        self.assertEqual(others, {"plan", "shellcheck", "secrets", "main-red", "main-stale"})
        for job in ("plan", "secrets"):
            self.assertNotRegex(jobs()[job], r"(?m)^    (if|needs):")
        self.assertIn("\n    if: ${{ always() }}\n", jobs()["shellcheck"])

    def test_the_required_job_ends_with_what_the_release_jobs_said(self):
        """Whatever its own steps said before, so that neither hides the other. On main both reports wait for the
        release jobs themselves, and this step would make a failure out of a run that a person cancelled."""
        *_, last = jobs()["shellcheck"].split("      - ")
        self.assertEqual(re.sub(r"(?m)^ *#.*\n", "", last).rstrip(), """\
name: the release jobs passed, or the plan left them out
        if: ${{ always() && github.event_name == 'pull_request' }}
        env:
          NEEDS: ${{ toJSON(needs) }}
        run: python3 scripts/ci/suites.py passed release-tests release-checks release-sets""")

    def test_a_push_to_main_runs_and_no_run_is_cancelled(self):
        self.assertIn("  push:\n    branches: [main]\n", WORKFLOW)
        # The default types, and the label that asks for everything.
        self.assertIn("types: [opened, synchronize, reopened, labeled]\n", WORKFLOW)
        self.assertNotRegex(WORKFLOW, r"(?m)^\s*(concurrency|cancel-in-progress):")

    def test_main_gets_a_full_run_every_night(self):
        """Without one, a red main is heard of only when a push run gets to its end. A schedule runs on main, and `plan`
        skips nothing on any event but a pull request."""
        self.assertRegex(WORKFLOW.split("\npermissions:")[0],
                         r"(?m)^  schedule:\n(    #.*\n)*    - cron: '\d+ \d+ \* \* \*'\n")
        self.assertEqual(suites.plan(ROOT, "schedule", {})[0], [])

    def test_main_reports_a_job_that_failed_and_a_run_that_a_person_cancelled(self):
        """The conditions themselves, worked out in Python. A job that reaches its timeout-minutes ends as cancelled in
        a run that nobody cancelled, so cancelled() stays false there and the job's result has to be the reason. A job
        that had failed before a person cancelled the run is still reported. One of the two jobs runs at most, or both
        could open an issue."""
        def runs(job, event, by_a_person, results):
            condition = re.search(r"(?s)    if: >-\n      \$\{\{ (.*?) \}\}\n", jobs()[job])[1]
            for github, python in (("needs.*.result", "results"), ("github.event_name", "event"), ("&&", " and "),
                                   ("||", " or "), ("!c", " not c")):
                condition = condition.replace(github, python)
            return eval(" ".join(condition.split()), {"__builtins__": {}}, {
                "event": event, "results": results, "contains": lambda many, one: one in many,
                "cancelled": lambda: by_a_person, "always": lambda: True})

        for event, by_a_person, results, red, stale in (
                ("push", False, ["success", "success"], False, False),
                ("push", False, ["success", "failure"], True, False),
                ("push", False, ["success", "cancelled"], True, False),  # it timed out
                ("push", False, ["success", "skipped"], True, False),
                ("push", True, ["success", "cancelled"], False, True),
                ("push", True, ["success", "skipped"], False, True),
                ("push", True, ["failure", "cancelled", "skipped"], True, False),
                ("schedule", False, ["success", "failure"], True, False),
                ("schedule", True, ["success", "cancelled"], False, True),
                ("pull_request", False, ["success", "failure", "skipped"], False, False),
                ("pull_request", True, ["failure", "cancelled"], False, False)):
            with self.subTest(event=event, by_a_person=by_a_person, results=results):
                self.assertEqual((runs("main-red", event, by_a_person, results),
                                  runs("main-stale", event, by_a_person, results)), (red, stale))

    def test_both_reports_wait_for_every_job_and_may_write_the_issue(self):
        for job, command in (("main-red", "failed"), ("main-stale", "stale")):
            with self.subTest(job=job):
                text = jobs()[job]
                needs = re.search(r"(?s)    needs: \[(.*?)\]", text)[1]
                self.assertEqual(set(re.split(r"[,\s]+", needs.strip())), set(jobs()) - {"main-red", "main-stale"})
                self.assertIn("issues: write", text)
                self.assertRegex(text, rf"run: python3 scripts/ci/main_red\.py {command}\n")
        self.assertIn("actions: read", jobs()["main-stale"])


class ScriptTests(unittest.TestCase):
    """The files of scripts/tests. One that nobody runs passes in silence."""
    # What is no test, each by its name: a pattern would let the next forgotten test through.
    HELPERS = {"made_up_release.py": "the release that test_ac_release_stopped.py starts and stops",
               "release_parts.py": "the made-up installers that the tests of a rows release ask",
               "release_records.py": "the made-up runs that the test_release_*.py read",
               "release_simple_pages.txt": "the pages that test_release_simple.py compares"}
    # A line that starts one, in a workflow or in a script of that folder. A filter or a comment only names it.
    STARTS = re.compile(r'(?m)^(?! *#).*?(?:(?:\bbash|\bpython3|\bpwsh -NoProfile -File) (?:leeroy/)?scripts/tests/'
                        r'|-s scripts/tests -p |" "\$scripts/tests/)([\w.-]+)(?: (\w+))?')
    # The parts of ac-release.sh, which runs all of them, or only the one that it is told.
    LISTED = re.compile(r"(?ms)^(scripts|checks|sets)=\((.*?)^\)")

    def started(self, text, only=""):
        """Each as often as this text starts it, by itself or by a script that it starts."""
        found = Counter(name for part, names in self.LISTED.findall(text) if only in ("", part)
                        for name in names.split())
        for name, part in self.STARTS.findall(text):
            found[name] += 1
            if name.endswith(".sh"):
                found += self.started((ROOT / "scripts/tests" / name).read_text(encoding="utf-8"), part)
        return found

    def test_one_of_the_three_release_jobs_runs_each_release_test_once(self):
        by_job = {job: self.started(text) for job, text in jobs().items()}
        release = {Path(path).name for path in TRACKED if re.match(r"scripts/tests/test_\w*release\w*\.py", path)}
        self.assertLess({"test_release_sets.py", "test_release_beside.py", "test_ac_release_patches.py"}, release)
        for name in sorted(release):
            with self.subTest(name=name):
                ran = {job: names[name] for job, names in by_job.items() if names[name]}
                self.assertEqual((list(ran.values()), set(ran) <= RELEASE), ([1], True), ran)

    def test_only_the_shellcheck_job_waits_for_the_release_jobs(self):
        """GitHub counts a skipped job as passed, so one that waited for a job that failed would hide it. This one is
        never skipped, and fails for them."""
        self.assertLess(RELEASE, set(jobs()))
        for job in jobs().keys() - {"main-red", "main-stale"}:
            with self.subTest(job=job):
                waits = re.search(r"(?m)^    needs: (.*)$", jobs()[job])
                self.assertEqual(set(re.findall(r"[\w-]+", waits[1] if waits else "")) - {"plan"},
                                 RELEASE if job == "shellcheck" else set())

    def test_every_one_is_run_or_named_as_no_test(self):
        there = {path.removeprefix("scripts/tests/") for path in TRACKED if path.startswith("scripts/tests/")}
        started = set().union(*(self.started(path.read_text(encoding="utf-8"))
                                for path in (ROOT / ".github/workflows").glob("*.yml")))
        self.assertEqual(there - started - set(self.HELPERS), set(), "no workflow runs it")
        self.assertEqual(set(self.HELPERS) - there, set(), "it is gone")
        self.assertEqual(set(self.HELPERS) & started, set(), "it is run, so it is a test")

    def test_a_line_that_only_names_one_does_not_run_it(self):
        for line, runs in (("        run: python3 scripts/tests/a.py --all", {"a.py"}),
                           ("          python3 leeroy/scripts/tests/a.py one \\", {"a.py"}),
                           ("        run: python3 -m unittest discover -s scripts/tests -p a.py", {"a.py"}),
                           ('exec "$python" "$scripts/tests/a.py"', {"a.py"}),
                           ("scripts=(\n  a.py b.py\n)\nsets=(\n  c.py\n)\n", {"a.py", "b.py", "c.py"}),
                           ("expected=(\n  a.py\n)\n", set()),
                           ("    paths: ['scripts/tests/a.py']", set()), ("      - 'scripts/tests/a.py'", set()),
                           ("        # run: python3 scripts/tests/a.py", set()),
                           ("        run: shellcheck scripts/tests/*.sh", set())):
            with self.subTest(line=line):
                self.assertEqual(set(self.started(line)), runs)


class PrReady(unittest.TestCase):
    """scripts/pr-ready.sh reads main's copy of the table to decide which skipped check it excuses before a merge. Its
    own functions run here on this table and this workflow, so neither side can change alone."""

    @classmethod
    def setUpClass(cls):
        cls.script = (ROOT / "scripts" / "pr-ready.sh").read_text(encoding="utf-8")
        python, = [p for p in re.findall(r"(?s)<<'PY'\n(.*?)\nPY\n", cls.script) if "def suite_names(" in p]
        functions = [node for node in ast.parse(python).body if isinstance(node, ast.FunctionDef)]
        cls.of = {"ast": ast, "json": json, "re": re, "sys": sys}
        exec(compile(ast.Module(functions, []), "pr-ready.sh", "exec"), cls.of)
        cls.table = Path(suites.__file__).relative_to(ROOT).as_posix()

    def test_it_reads_this_table_and_this_workflow(self):
        self.assertIn(f'object(expression:"main:{self.table}")', self.script)
        self.assertIn("/actions/workflows/ci.yml/runs?", self.script)
        text = (ROOT / self.table).read_text(encoding="utf-8")
        self.assertEqual(self.of["suite_names"]({"text": text}), list(suites.SUITES))

    def test_it_excuses_each_suite_that_plan_skipped_and_no_other_job(self):
        for job, text in jobs().items():
            with self.subTest(job=job):
                self.assertNotRegex(text, r"(?m)^    (name|strategy):", "the check would not have the job's name")
                done = {"status": "completed", "conclusion": "success"}
                self.of.update(closed=None, suites=list(suites.SUITES), ci={"id": 1, "run_attempt": 1, **done}, jobs=[
                    {"id": n, "name": name, **done, **({"conclusion": "skipped"} if name == job else {})}
                    for n, name in enumerate(jobs())])
                check = {"detailsUrl": f"https://github.com/o/r/actions/runs/1/job/{list(jobs()).index(job)}"}
                excused = self.of["not_excused"](job, check) is None
                self.assertEqual(excused, job in suites.SUITES)

    def test_it_excuses_nothing_when_a_pull_request_changes_these_files(self):
        for file, excuses in ((".github/workflows/ci.yml", False), (self.table, False),
                              ("scripts/ci/main_red.py", False), ("voice/leeroy_voice/config.py", True)):
            with self.subTest(file=file):
                self.of.update(suites=list(suites.SUITES), pr={"changedFiles": 1}, repository={"object": {}},
                               load=lambda name: [[{"filename": file, "status": "modified"}]])
                self.assertEqual(self.of["nothing_excused"]() is None, excuses)


class MainRed(unittest.TestCase):
    """What main_red.py says, with a stand-in for gh."""
    NOW = datetime(2026, 12, 25, 12, 0, tzinfo=timezone.utc)

    def run_(self, hours, conclusion, event="push"):
        return {"event": event, "conclusion": conclusion, "html_url": f"https://run/{hours}",
                "created_at": (self.NOW - timedelta(hours=hours)).strftime("%Y-%m-%dT%H:%M:%SZ")}

    def test_every_job_that_did_not_pass_is_named(self):
        needs = {"plan": {"result": "success"}, "mind": {"result": "failure"}, "voice": {"result": "cancelled"}}
        text = main_red.failed(needs, "abc", "https://run/1")
        self.assertIn("abc", text)
        self.assertIn("mind failure, voice cancelled", text)
        self.assertIn("https://run/1", text)
        self.assertNotIn("plan", text)

    def test_main_is_stale_when_its_newest_finished_run_is_older_than_a_day(self):
        cancelled = [self.run_(h, "cancelled") for h in (1, 2, 23)]
        for runs, says in (([*cancelled, self.run_(23.9, "success")], None),
                           ([*cancelled, self.run_(23.9, "failure")], None),  # its own run reported it
                           ([*cancelled, self.run_(23.9, "success", "schedule")], None),
                           ([*cancelled, self.run_(24.1, "success"), self.run_(30, "success")], "https://run/24.1"),
                           # A fork's branch called main shows up under the same filter.
                           ([self.run_(1, "success", "pull_request"), self.run_(40, "success")], "https://run/40"),
                           (cancelled, "None of main's last 3"), ([], "None of main's last 0")):
            with self.subTest(runs=[(r["event"], r["conclusion"], r["html_url"]) for r in runs]):
                text = main_red.stale(runs, self.NOW)
                self.assertIsNone(text) if says is None else self.assertIn(says, text)

    def report(self, open_issue):
        calls = []

        def gh(*args):
            calls.append(args)
            return open_issue if args[:2] == ("issue", "list") else ""

        main_red.report("the text", gh)
        return [(c[:2], "the text" in " ".join(c)) for c in calls]

    def test_it_opens_one_issue_and_then_comments_on_it(self):
        self.assertEqual(self.report(""), [(("label", "create"), False), (("issue", "list"), False),
                                           (("issue", "create"), True)])
        self.assertEqual(self.report("12\n"), [(("label", "create"), False), (("issue", "list"), False),
                                               (("issue", "comment"), True)])


if __name__ == "__main__":
    unittest.main()
