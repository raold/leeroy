"""scripts/dojo/preflight.ps1 against a synthetic install. Needs pwsh and git; skipped without them.

Everything lives in a temporary directory: a fake live install (its own git repos, configs with fake credentials, a
Data folder) next to a dojo layout derived from it. Nothing here reads the real install.

Links are junctions on Windows and directory symlinks elsewhere, so the Linux CI job exercises the symlink paths
only; the junction paths (Get-Item LinkType 'Junction', ResolveLinkTarget on a junction) run only where these tests
run on Windows. GitHub's Linux runners cannot create a junction.
"""

import contextlib
import copy
import hashlib
import json
import os
import re
import shutil
import socket
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path

import test_patrolrez_run
from leeroy_dojo.realm import conf

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "dojo" / "preflight.ps1"
RULES = REPO / "scripts" / "dojo" / "training-rules.json"
TRAIN_PORT = 13306
PWSH = shutil.which("pwsh")
GIT = shutil.which("git")

# The parts of mod-dojo the preflight checks: a .cmake and a loader named after the folder, shipped off.
DOJO_MODULE_FILES = {
    "mod-dojo.cmake": "# dojo\n",
    "src/mod_dojo_loader.cpp": "void AddSC_dojo_world();\n\nvoid Addmod_dojoScripts()\n{\n    AddSC_dojo_world();\n}\n",
    "conf/mod_dojo.conf.dist": "[worldserver]\nDojo.Enable = 0\n",
}

LIVE_PW = "livepw-7c3x"
LIVE_USER = "liveuser7"
TRAIN_PW = "trainpw-9d1x"
TRAIN_USER = "trainuser8"


def git(cwd: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", "-c", "user.name=dojo-test", "-c", "user.email=dojo@invalid", "-c", "init.defaultBranch=main",
         "-c", "commit.gpgsign=false", *args],
        cwd=cwd, check=True, capture_output=True, text=True)
    return result.stdout.strip()


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def make_repo(path: Path, files: dict[str, str]) -> None:
    for rel, text in files.items():
        write(path / rel, text)
    git(path, "init", "-q")
    git(path, "add", "-A")
    git(path, "commit", "-q", "-m", "baseline")


def link_dir(target: Path, link: Path) -> None:
    if os.name == "nt":
        import _winapi
        _winapi.CreateJunction(str(target), str(link))
    else:
        os.symlink(target, link, target_is_directory=True)


def unlink_dir(link: Path) -> None:
    if os.name == "nt":
        os.rmdir(link)
    else:
        os.unlink(link)


def free_ports(count: int) -> list[int]:
    sockets = [socket.socket() for _ in range(count)]
    try:
        for s in sockets:
            s.bind(("127.0.0.1", 0))
        return [s.getsockname()[1] for s in sockets]
    finally:
        for s in sockets:
            s.close()


def db(user: str, pw: str, schema: str, host: str = "127.0.0.1", port: int | str = 3306) -> str:
    return f'"{host};{port};{user};{pw};{schema}"'


def synthetic_dist(rules: conf.FileRules) -> str:
    """A small .dist with every key the rules name: ordinary keys at their stock value, training keys at some other
    value (as a real .dist has them), isolation keys at a placeholder, plus one stock key no rule mentions."""
    def other(value: str) -> str:
        return {"0": "1", "1": "0", "": "food,taxi,raid", "127.0.0.1": "0.0.0.0"}.get(value, "stock")

    lines = ["# synthetic .dist", "StockOnly = 7"]
    for key, value in rules.ordinary.items():
        lines.append(f"{key} = {value}")
    for key, value in rules.training.items():
        v = other(value)
        lines.append(f'{key} = "{v}"' if not v.isdigit() else f"{key} = {v}")
    for key in sorted(rules.isolation):
        lines.append(f"{key} = 0" if key.endswith("Port") or key == "UseProcessors" else f'{key} = ""')
    return "\n".join(lines) + "\n"


def snapshot(*roots: Path) -> dict[str, tuple[int, str]]:
    """Every file under roots (git internals included) by size and SHA-256, and every directory."""
    seen: dict[str, tuple[int, str]] = {}
    for root in roots:
        for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
            seen[dirpath] = (-1, "dir")
            for name in filenames:
                path = Path(dirpath) / name
                data = path.read_bytes()
                seen[str(path)] = (len(data), hashlib.sha256(data).hexdigest())
    return seen


@unittest.skipUnless(PWSH and GIT, "needs pwsh and git")
class PreflightTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="dojo-preflight-"))
        cls.links: list[Path] = []
        t = cls.tmp
        live = t / "live"
        cls.live = live
        make_repo(live, {"README.md": "live install\n", ".gitignore": "*\n!README.md\n!.gitignore\n"})
        cls.live_core = live / "azerothcore-wotlk"
        make_repo(cls.live_core, {"src/server/README": "core\n", "modules/.gitkeep": "",
                                  ".gitignore": "modules/mod-playerbots/\n"})
        cls.live_pb = cls.live_core / "modules" / "mod-playerbots"
        make_repo(cls.live_pb, {"src/Bot/PlayerbotAI.cpp": "// bots\n", "mod-playerbots.cmake": "# bots\n",
                                "src/Script/playerbots_loader.cpp": "void Addmod_playerbotsScripts() { }\n"})
        write(live / "build" / "CMakeCache.txt", f"CMAKE_HOME_DIRECTORY:INTERNAL={cls.live_core.as_posix()}\n")
        configs = live / "build" / "bin" / "RelWithDebInfo" / "configs"
        cls.live_configs = configs
        write(configs / "worldserver.conf", "\n".join([
            "# live",
            f"LoginDatabaseInfo     = {db(LIVE_USER, LIVE_PW, 'acore_auth')}",
            f"WorldDatabaseInfo     = {db(LIVE_USER, LIVE_PW, 'acore_world')}",
            f"CharacterDatabaseInfo = {db(LIVE_USER, LIVE_PW, 'acore_characters')}",
            "WorldServerPort = 8085", ""]))
        write(configs / "authserver.conf",
              f"LoginDatabaseInfo = {db(LIVE_USER, LIVE_PW, 'acore_auth')}\nRealmServerPort = 3724\n")
        write(configs / "modules" / "playerbots.conf",
              f"PlayerbotsDatabaseInfo = {db(LIVE_USER, LIVE_PW, 'acore_playerbots')}\n")
        cls.assets = live / "build" / "bin" / "RelWithDebInfo" / "Data"
        for sub in ("dbc", "maps", "vmaps", "mmaps"):
            (cls.assets / sub).mkdir(parents=True)
        (live / "modules" / "mod-leeroy").mkdir(parents=True)
        (live / "mind-data").mkdir()

        source = t / "wt"
        cls.source = source
        cls.dojo_module = source / "modules" / "mod-dojo"
        for rel, text in DOJO_MODULE_FILES.items():
            write(cls.dojo_module / rel, text)
        (source / "dojo" / "leeroy_dojo").mkdir(parents=True)
        write(source / "scripts" / "dojo" / "training-rules.json", RULES.read_text(encoding="utf-8"))
        make_repo(source, {})
        cls.core = t / "core"
        cls.pb = t / "pb"
        git(t, "clone", "-q", str(cls.live_core), str(cls.core))
        git(t, "clone", "-q", str(cls.live_pb), str(cls.pb))
        cls.link(cls.pb, cls.core / "modules" / "mod-playerbots")
        cls.link(source / "modules" / "mod-dojo", cls.core / "modules" / "mod-dojo")

        runtime = t / "rt" / "instances" / "t1"
        cls.runtime = runtime
        (t / "rt" / "build").mkdir(parents=True)
        write(runtime / "dojo.marker", json.dumps({"marker": "leeroy-dojo-training", "instance": "t1"}))
        world, auth, ra = free_ports(3)
        cls.world, cls.auth, cls.ra = world, auth, ra
        cls.train_configs = runtime / "configs"
        cls.dist_configs = t / "rt" / "build" / "bin" / "RelWithDebInfo" / "configs"
        isolation = {
            "worldserver.conf": {
                "LoginDatabaseInfo": db(TRAIN_USER, TRAIN_PW, "dojo_auth", port=TRAIN_PORT).strip('"'),
                "WorldDatabaseInfo": db(TRAIN_USER, TRAIN_PW, "dojo_world", port=TRAIN_PORT).strip('"'),
                "CharacterDatabaseInfo": db(TRAIN_USER, TRAIN_PW, "dojo_characters", port=TRAIN_PORT).strip('"'),
                "SourceDirectory": cls.core.as_posix(), "DataDir": cls.assets.as_posix(),
                "LogsDir": (runtime / "logs").as_posix(), "TempDir": (runtime / "tmp").as_posix(),
                "WorldServerPort": str(world), "Ra.Port": str(ra)},
            "modules/playerbots.conf": {
                "PlayerbotsDatabaseInfo": db(TRAIN_USER, TRAIN_PW, "dojo_playerbots", port=TRAIN_PORT).strip('"')},
            "modules/mod_dojo.conf": {"Dojo.Instance": "t1"},
        }
        cls.rules = conf.load_rules(RULES)
        for name, rules in cls.rules.items():
            dist = synthetic_dist(rules)
            write(cls.dist_configs / rules.dist, dist)
            write(cls.train_configs / name, conf.render(dist, {**rules.training, **isolation[name]}))
        write(cls.train_configs / "authserver.conf",
              f"LoginDatabaseInfo = {db(TRAIN_USER, TRAIN_PW, 'dojo_auth', port=TRAIN_PORT)}\nRealmServerPort = {auth}\n")
        cls.mysql_base = t / "mysql84"
        write(cls.mysql_base / "bin" / ("mysqld.exe" if os.name == "nt" else "mysqld"), "")

        cls.data = t / "dd"
        cls.layout = {
            "format": 1,
            "marker": "leeroy-dojo-training",
            "instance": "t1",
            "roots": {"source": source.as_posix(), "core": cls.core.as_posix(), "playerbots": cls.pb.as_posix(),
                      "build": (t / "rt" / "build").as_posix(), "runtime": runtime.as_posix(),
                      "data": cls.data.as_posix()},
            "provenance": (cls.data / "manifests" / "provenance.json").as_posix(),
            "modules": ["mod-playerbots", "mod-dojo"],
            "assets": cls.assets.as_posix(),
            "database": {"host": "127.0.0.1", "port": TRAIN_PORT, "user": TRAIN_USER,
                         "schemas": {"auth": "dojo_auth", "characters": "dojo_characters", "world": "dojo_world",
                                     "playerbots": "dojo_playerbots"},
                         "server": {"basedir": cls.mysql_base.as_posix(), "root": (t / "rt" / "mysql").as_posix(),
                                    "buffer_pool": "256M"}},
            "ports": {"auth": auth, "world": world, "ra": ra, "dojo_host": "127.0.0.1", "dojo": 0},
            "production": {"install_root": live.as_posix(), "core": cls.live_core.as_posix(),
                           "build": (live / "build").as_posix(), "configs": configs.as_posix(),
                           "modules": (live / "modules").as_posix(), "protected": [(live / "mind-data").as_posix()],
                           "databases": [{"host": "127.0.0.1", "port": 3306, "schema": "acore_world"}],
                           "ports": [3306, 33060, 3724, 8085, 7878]},
        }
        cls.runs = 0
        code, report, output = cls.run_preflight(cls.layout, "-WriteProvenance")
        if code != 0:
            raise AssertionError(f"provenance not written: {output}")

    @classmethod
    def tearDownClass(cls):
        for link in cls.links:
            if link.exists() or link.is_symlink():
                unlink_dir(link)
        shutil.rmtree(cls.tmp, ignore_errors=True)

    @classmethod
    def link(cls, target: Path, link: Path) -> None:
        link_dir(target, link)
        cls.links.append(link)

    @classmethod
    def run_preflight(cls, layout: dict, *extra: str, as_json: bool = True, env: dict | None = None):
        cls.runs += 1
        path = cls.tmp / f"layout-{cls.runs}.json"
        path.write_text(json.dumps(layout), encoding="utf-8")
        args = [PWSH, "-NoProfile", "-NonInteractive", "-File", str(SCRIPT), "-Layout", str(path), *extra]
        if as_json:
            args.append("-Json")
        result = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", timeout=180, env=env)
        output = result.stdout + result.stderr
        report = json.loads(result.stdout) if as_json and result.stdout.strip().startswith("{") else None
        return result.returncode, report, output

    def failures(self, report: dict) -> dict[str, str]:
        return {c["check"]: c["detail"] for c in report["checks"] if c["status"] == "FAIL"}

    def assert_no_secrets(self, output: str) -> None:
        for secret in (LIVE_PW, TRAIN_PW, LIVE_USER, TRAIN_USER):
            self.assertNotIn(secret, output)

    def changed(self, **edits) -> dict:
        layout = copy.deepcopy(self.layout)
        for dotted, value in edits.items():
            node = layout
            keys = dotted.split("__")
            for key in keys[:-1]:
                node = node[key]
            node[keys[-1]] = value
        return layout

    @staticmethod
    @contextlib.contextmanager
    def with_file(path: Path, text: str | None):
        """Sets path's text (None removes it) for the block, then puts the original back."""
        original = path.read_bytes() if path.exists() else None
        if text is None:
            path.unlink(missing_ok=True)
        else:
            write(path, text)
        try:
            yield
        finally:
            if original is None:
                path.unlink(missing_ok=True)
            else:
                path.write_bytes(original)

    def test_accepts_the_synthetic_layout(self):
        code, report, output = self.run_preflight(self.layout)
        self.assertEqual(self.failures(report), {}, output)
        self.assertEqual(code, 0)
        self.assertTrue(report["ok"])
        checks = {c["check"]: c for c in report["checks"]}
        for name in ("production", "root source", "root core", "root runtime", "module mod-dojo",
                     "module mod-playerbots", "links core", "links module mod-dojo", "marker", "provenance",
                     "baseline core", "baseline playerbots", "assets", "port world", "port auth",
                     "config WorldServerPort", "config RealmServerPort", "database layout world",
                     "database training worldserver.conf WorldDatabaseInfo",
                     "database training authserver.conf LoginDatabaseInfo", "config SourceDirectory",
                     "toolchain git"):
            self.assertIn(name, checks, output)
        self.assertIn("junction", checks["module mod-dojo"]["detail"])
        self.assert_no_secrets(output)

    def test_text_report_names_roots_without_credentials(self):
        code, _, output = self.run_preflight(self.layout, as_json=False)
        self.assertEqual(code, 0, output)
        self.assertIn("preflight: ok", output)
        self.assertIn(self.core.as_posix().lower(), output.lower())
        self.assert_no_secrets(output)

    def test_rejects_the_production_build_tree(self):
        layout = self.changed(roots__build=self.layout["production"]["build"])
        code, report, output = self.run_preflight(layout)
        self.assertEqual(code, 1)
        self.assertIn("production build", self.failures(report)["root build"])
        self.assert_no_secrets(output)

    def test_rejects_a_root_that_contains_the_live_install(self):
        """The reviewer's probe: a data root above the live install used to pass (the check ran one way only)."""
        for root, value in (("data", self.tmp.as_posix()), ("runtime", self.live.parent.as_posix()),
                            ("build", self.live.as_posix() + "/build/..")):
            code, report, _ = self.run_preflight(self.changed(**{f"roots__{root}": value}))
            self.assertEqual(code, 1, root)
            detail = self.failures(report)[f"root {root}"]
            self.assertTrue("contains the live install" in detail or "live install checkout" in detail, detail)
        code, report, _ = self.run_preflight(self.changed(roots__data=(self.live / "build" / "bin").as_posix()))
        self.assertIn("contains the production configs", self.failures(report)["root data"])

    def test_rejects_the_production_config_directory(self):
        layout = self.changed(roots__configs=self.layout["production"]["configs"])
        code, report, output = self.run_preflight(layout)
        self.assertEqual(code, 1)
        self.assertIn("production configuration", self.failures(report)["config target"])
        self.assert_no_secrets(output)

    def test_configs_beside_the_exe_must_link_to_the_training_configs(self):
        """Core #28351 reads module configs from <exe dir>/configs/ on Windows: runtime/bin/configs is either absent
        (a note) or a link to the training configs the other checks read; a link to the live configs or a separate
        folder there fails."""
        exe_configs = self.runtime / "bin" / "configs"
        exe_configs.parent.mkdir(exist_ok=True)
        status = lambda report: {c["check"]: c for c in report["checks"]}["config beside the exe"]  # noqa: E731
        code, report, output = self.run_preflight(self.layout)
        self.assertEqual((code, status(report)["status"]), (0, "note"), output)
        for target, want in ((self.train_configs, "ok"), (self.live_configs, "FAIL")):
            link_dir(target, exe_configs)
            try:
                code, report, output = self.run_preflight(self.layout)
            finally:
                unlink_dir(exe_configs)
            self.assertEqual(status(report)["status"], want, output)
            self.assertEqual(code, 0 if want == "ok" else 1, output)
            self.assert_no_secrets(output)
        self.assertIn("not a link to the training configs", status(report)["detail"])
        shutil.copytree(self.train_configs, exe_configs)
        try:
            code, report, output = self.run_preflight(self.layout)
        finally:
            shutil.rmtree(exe_configs)
        self.assertEqual((code, status(report)["status"]), (1, "FAIL"), output)

    def test_rejects_a_config_that_loads_sql_from_the_live_core(self):
        conf = self.train_configs / "worldserver.conf"
        original = conf.read_text(encoding="utf-8")
        with self.with_file(conf, original.replace(self.core.as_posix(), self.live_core.as_posix())):
            code, report, _ = self.run_preflight(self.layout)
        self.assertEqual(code, 1)
        self.assertIn("config SourceDirectory", self.failures(report))

    def test_rejects_an_external_junction(self):
        link = self.core / "modules" / "mod-leeroy"
        link_dir(Path(self.layout["production"]["modules"]) / "mod-leeroy", link)
        try:
            code, report, output = self.run_preflight(self.changed(modules=["mod-playerbots", "mod-dojo", "mod-leeroy"]))
            code_default, report_default, _ = self.run_preflight(self.layout)
        finally:
            unlink_dir(link)
        self.assertEqual(code, 1)
        self.assertIn("external junction", self.failures(report)["module mod-leeroy"], output)
        self.assertEqual(code_default, 1)
        self.assertIn("not in the training module set", self.failures(report_default)["module mod-leeroy"])

    def test_rejects_mod_dojo_linked_outside_the_source(self):
        link = self.core / "modules" / "mod-dojo"
        unlink_dir(link)
        link_dir(Path(self.layout["production"]["modules"]) / "mod-leeroy", link)
        try:
            code, report, _ = self.run_preflight(self.layout)
        finally:
            unlink_dir(link)
            link_dir(Path(self.layout["roots"]["source"]) / "modules" / "mod-dojo", link)
        self.assertEqual(code, 1)
        self.assertIn("external junction", self.failures(report)["module mod-dojo"])

    def test_rejects_a_link_nested_inside_a_module_or_the_core(self):
        """The reviewer's probe: mod-dojo/src as a junction into the live mod-leeroy used to pass."""
        for label, link, target in (
                ("link module mod-dojo", self.dojo_module / "src" / "Runtime", self.live / "modules" / "mod-leeroy"),
                ("link module mod-playerbots", self.pb / "src" / "live", self.live_pb / "src"),
                ("link core", self.core / "src" / "server" / "shared", self.live_core / "src")):
            with self.subTest(label):
                link_dir(target, link)
                try:
                    code, report, _ = self.run_preflight(self.layout)
                finally:
                    unlink_dir(link)
                self.assertEqual(code, 1)
                self.assertIn("leaves the isolated checkouts", self.failures(report)[label])
        inside = self.source / "modules" / "mod-dojo" / "shared"
        link_dir(self.source / "dojo", inside)
        try:
            code, report, output = self.run_preflight(self.layout)
        finally:
            unlink_dir(inside)
        self.assertEqual((code, self.failures(report)), (0, {}), "a link within the isolated checkouts is fine")

    @contextlib.contextmanager
    def ignored(self, **files):
        """Files that git ignores in their checkout, by its root's name: each `hidden*`, all of a tmp/ and every
        CMakeLists.txt here, and in the core every module, as AzerothCore's own .gitignore has it."""
        with contextlib.ExitStack() as stack:
            for name, paths in files.items():
                root = dict(core=self.core, playerbots=self.pb, source=self.source, dungeonclear=self.tmp / "dc")[name]
                rules = "hidden*\ntmp/\nCMakeLists.txt\n" + ("/modules/*\n" if name == "core" else "")
                stack.enter_context(self.with_file(root / ".git/info/exclude", rules))
                for path in paths:
                    stack.enter_context(self.with_file(root / path, "x\n"))
                self.assertNotRegex(git(root, "status", "--porcelain"), "hidden|tmp|CMakeLists")
            yield

    @contextlib.contextmanager
    def moved(self, made: Path, place: Path):
        """A folder made elsewhere, in its place for the block: a clone's read-only objects are never deleted here."""
        made.rename(place)
        try:
            yield
        finally:
            place.rename(made)

    def named(self, report, name: str) -> set[str]:
        """The files a checkout is refused for, each by its whole path."""
        detail = self.failures(report).get(f"ignored {name}", "")
        listed = re.search(r": (.+?);", detail)
        return set(listed[1].split(", ")) if listed else set()

    def test_rejects_an_ignored_file_where_the_build_reads(self):
        """`git status` is silent about it, so the checkout counts as clean, and the build takes it all the same:
        AzerothCore ignores src/server/scripts/Custom/* and conf/* (2026-12-24)."""
        checkout = ("src/server/scripts/Custom/hidden.cpp", "src/Bot/tmp/any.ending", "conf/hidden.cmake",
                    "conf/hidden.conf.dist", "deps/lib/hidden.h.in", "hidden_root.cmake", "CMakeLists.txt",
                    "src/hidden.rej.cpp", "src/hidden.cpp.bak", "src/__pycache__/hidden.cpp")
        module = ("src/Lib/hidden.inl", "conf/hidden.conf.dist", "deps/hidden.hpp", "hidden_root.cmake",
                  "CMakeLists.txt", "src/__pycache__/hidden.cpp")
        files = dict(core=(*checkout, "modules/hidden.hpp"), playerbots=checkout, dungeonclear=checkout,
                     source=tuple(f"modules/mod-dojo/{path}" for path in module))
        if not (self.tmp / "dc").exists():
            make_repo(self.tmp / "dc", {"README.md": "dungeon-clear\n"})
        with self.ignored(**files):
            code, report, output = self.run_preflight(self.changed(  # a layout's fourth checkout counts with its module
                modules=["mod-playerbots", "mod-dojo", "mod-dungeon-clear"],
                roots__dungeonclear=(self.tmp / "dc").as_posix()))
        self.assertEqual(code, 1, output)
        for name, paths in files.items():
            with self.subTest(root=name):
                self.assertEqual(self.named(report, name), set(paths), output)

    def test_rejects_ignored_sql_where_the_updater_reads(self):
        """The world applies every .sql below data/sql at its next start, and the rows stay when the file is gone:
        AzerothCore ignores data/sql/custom/* (review of #831, I1)."""
        files = dict(core=("data/sql/custom/db_world/hidden.sql",), playerbots=("data/sql/world/base/hidden.sql",),
                     source=("modules/mod-dojo/data/sql/db-world/hidden.sql",))
        with self.ignored(**files):
            code, report, output = self.run_preflight(self.layout)
        self.assertEqual(code, 1, output)
        for name, paths in files.items():
            with self.subTest(root=name):
                self.assertEqual(self.named(report, name), set(paths), output)

    def test_accepts_ignored_files_the_build_never_reads(self):
        """What a refused patch, a merge or Python leaves beside the sources, and anything elsewhere."""
        with self.ignored(core=("src/server/hidden.cpp.rej", "src/server/hidden.cpp.orig", "var/hidden.cpp"),
                          playerbots=("src/Bot/hidden.h.rej", "data/hidden.cpp"),
                          source=("modules/mod-dojo/src/__pycache__/hidden.pyc", "modules/mod-dojo/tests/hidden.cpp",
                                  "dojo/hidden.py")):
            code, report, output = self.run_preflight(self.layout)
        self.assertEqual((code, self.failures(report)), (0, {}), output)

    def test_a_repository_of_its_own_counts_only_where_the_build_reads(self):
        """Git lists an ignored clone whatever it is asked about: a session's worktree in a checkout stops no run."""
        made = self.tmp / "clone"
        make_repo(made, {"src/any.cpp": "x\n"})
        for root, place, refused in ((self.core, "hidden-clone", False), (self.source, "hidden-clone", False),
                                     (self.source, "modules/mod-dojo/tests/hidden-clone", False),
                                     (self.pb, "data/hidden-clone", False),
                                     (self.core, "src/hidden-clone", True), (self.pb, "src/hidden-clone", True),
                                     (self.source, "modules/hidden-clone", True),
                                     (self.source, "modules/mod-dojo/src/hidden-clone", True),
                                     (self.source, "modules/hidden-module/data", True)):  # its sql/ is the updater's
            name = {self.core: "core", self.pb: "playerbots", self.source: "source"}[root]
            (root / place).parent.mkdir(parents=True, exist_ok=True)
            with self.subTest(root=name, place=place), self.ignored(**{name: ()}), self.moved(made, root / place):
                code, report, output = self.run_preflight(self.layout)
                expected = (1, {f"{place}/"}) if refused else (0, set())
                self.assertEqual((code, self.named(report, name)), expected, output)

    def test_looks_for_ignored_files_behind_a_module_link(self):
        """The core says nothing of what lies behind its links; the checkout a link leads into is asked itself."""
        link, hidden = self.core / "modules" / "mod-leeroy", "modules/mod-leeroy/src/hidden.cpp"
        with self.ignored(core=(), source=(hidden,)):
            link_dir(self.source / "modules" / "mod-leeroy", link)
            try:
                self.assertNotIn("leeroy", git(self.core, "status", "--porcelain", "--untracked-files=all"))
                code, report, output = self.run_preflight(
                    self.changed(modules=["mod-playerbots", "mod-dojo", "mod-leeroy"]))
            finally:
                unlink_dir(link)
        self.assertEqual(code, 1, output)
        self.assertEqual(self.named(report, "source"), {hidden}, output)
        self.assertNotIn("ignored core", self.failures(report))

    def test_rejects_a_module_linked_into_a_place_nobody_asks_about(self):
        """Every checkout is asked about its sources only, so a copy in the core's var/ or in another module's tests
        would be compiled unseen: a module's link leads to the source's folder of its name (review of #831, I3)."""
        link = self.core / "modules" / "mod-leeroy"
        loader = "void Addmod_leeroyScripts() { }\n"
        for place, refused in ((self.core / "var/tmp/mod-leeroy", True), (self.pb / "tmp/mod-leeroy", True),
                               (self.source / "modules/mod-dojo/tests/mod-leeroy", True),
                               (self.source / "modules/mod-leeroy", False)):
            with self.subTest(place=place.relative_to(self.tmp).as_posix()), self.ignored(core=(), playerbots=()), \
                    self.with_file(place / "src/leeroy_loader.cpp", loader):
                link_dir(place, link)
                try:
                    code, report, output = self.run_preflight(
                        self.changed(modules=["mod-playerbots", "mod-dojo", "mod-leeroy"]))
                finally:
                    unlink_dir(link)
                self.assertEqual("source root's modules/mod-leeroy" in self.failures(report).get(
                    "module mod-leeroy", ""), refused, output)

    def test_rejects_the_layout_s_own_modules_linked_into_such_a_place(self):
        """A copy inside the right checkout is not that checkout (second look at #831, N4)."""
        clear = self.tmp / "dc"
        if not clear.exists():
            make_repo(clear, {"README.md": "dungeon-clear\n"})
        layout = self.changed(modules=["mod-playerbots", "mod-dojo", "mod-dungeon-clear"],
                              roots__dungeonclear=clear.as_posix())
        for name, home, place, root in (
                ("mod-playerbots", self.pb, self.pb / "tmp/copy", "the playerbots root"),
                ("mod-dungeon-clear", None, clear / "tmp/copy", "the dungeonclear root"),
                ("mod-dojo", self.dojo_module, self.dojo_module / "tests/hidden-copy",
                 "the source root's modules/mod-dojo")):
            link = self.core / "modules" / name
            with self.subTest(name=name), self.ignored(core=(), playerbots=(), source=(), dungeonclear=()), \
                    self.with_file(place / "src/any.cpp", "x\n"):
                if home:
                    unlink_dir(link)
                link_dir(place, link)
                try:
                    code, report, output = self.run_preflight(layout)
                finally:
                    unlink_dir(link)
                    if home:
                        link_dir(home, link)
                self.assertEqual(code, 1, output)
                self.assertIn(f"copy, not {root}", self.failures(report).get(f"module {name}", ""), output)

    def test_rejects_a_module_folder_that_is_no_link(self):
        """The build would compile it, the core ignores it, and no checkout's commit names it. Git lists a clone by its
        folder alone, just like a link on Windows."""
        loader = {"src/leeroy_loader.cpp": "void Addmod_leeroyScripts() { }\n"}
        write(self.tmp / "leeroy-copy" / "src" / "leeroy_loader.cpp", loader["src/leeroy_loader.cpp"])
        make_repo(self.tmp / "leeroy-clone", loader)
        for kind, listed in (("leeroy-copy", "modules/mod-leeroy/src/leeroy_loader.cpp"),
                             ("leeroy-clone", "modules/mod-leeroy/")):
            with self.subTest(kind=kind), self.ignored(core=()), \
                    self.moved(self.tmp / kind, self.core / "modules" / "mod-leeroy"):
                code, report, output = self.run_preflight(
                    self.changed(modules=["mod-playerbots", "mod-dojo", "mod-leeroy"]))
                self.assertEqual((code, self.named(report, "core")), (1, {listed}), output)
                self.assertIn("link a module from its checkout", self.failures(report)["ignored core"])

    def test_rejects_a_checkout_whose_ignored_files_git_cannot_list(self):
        repo = self.source / ".git"
        repo.rename(self.source / "git-away")
        try:
            code, report, output = self.run_preflight(self.layout)
        finally:
            (self.source / "git-away").rename(repo)
        self.assertEqual(code, 1, output)
        self.assertIn("git cannot list", self.failures(report).get("ignored source", ""), output)

    def test_rejects_module_files_that_do_not_follow_the_folder_name(self):
        """CLAUDE.md build trap 1: CMake includes only <dir>/<dir>.cmake and the loader calls Add<dir>Scripts(), so a
        .cmake or loader named for another folder is skipped silently or fails to link."""
        dojo = self.dojo_module
        loader = dojo / "src" / "mod_dojo_loader.cpp"
        cases = (
            ("module rules mod-dojo", {dojo / "mod-dojo.cmake": None, dojo / "mod-dojo-master.cmake": "# dojo\n"},
             "would be skipped silently"),
            ("module rules mod-dojo", {dojo / "mod-dojo.cmake": None}, "has no mod-dojo.cmake"),
            ("module rules mod-dojo", {loader: "void Addmod_dojo_masterScripts()\n{\n}\n"},
             "defines no Addmod_dojoScripts()"),
            ("module rules mod-dojo", {loader: "void Addmod_dojoScripts();\n"}, "defines no Addmod_dojoScripts()"),
            ("module rules mod-playerbots", {self.pb / "src" / "Script" / "playerbots_loader.cpp": None},
             "defines no Addmod_playerbotsScripts()"),
        )
        for check, files, words in cases:
            with self.subTest(check=check, words=words, files=[p.name for p in files]):
                with contextlib.ExitStack() as stack:
                    for path, text in files.items():
                        stack.enter_context(self.with_file(path, text))
                    code, report, output = self.run_preflight(self.layout)
                self.assertEqual(code, 1, output)
                self.assertIn(words, self.failures(report).get(check, ""), output)
        code, report, output = self.run_preflight(self.layout)
        self.assertEqual((code, self.failures(report)), (0, {}), output)

    def test_rejects_a_mod_dojo_that_ships_on(self):
        dist = self.dojo_module / "conf" / "mod_dojo.conf.dist"
        for text in ("[worldserver]\nDojo.Enable = 1\n", "[worldserver]\n", None):
            with self.subTest(text=text):
                with self.with_file(dist, text):
                    code, report, _ = self.run_preflight(self.layout)
                self.assertEqual(code, 1)
                self.assertIn("does not ship Dojo.Enable = 0", self.failures(report)["module rules mod-dojo"])

    def test_configure_and_build_refuse_what_the_preflight_refuses(self):
        """Both stop before CMake when the preflight fails, here on the live build tree as roots.build."""
        layout_path = self.tmp / "layout-refused.json"
        layout_path.write_text(json.dumps(self.changed(roots__build=self.layout["production"]["build"])),
                               encoding="utf-8")
        before = snapshot(self.live, self.tmp / "rt")
        for script in ("configure.ps1", "build.ps1"):
            with self.subTest(script=script):
                result = subprocess.run(
                    [PWSH, "-NoProfile", "-NonInteractive", "-File", str(SCRIPT.parent / script), "-Layout",
                     str(layout_path)], capture_output=True, text=True, encoding="utf-8", timeout=300)
                output = result.stdout + result.stderr
                self.assertEqual(result.returncode, 1, output)
                expected = "preflight did not pass" if os.name == "nt" else "Windows-only"
                self.assertIn(expected, output)
                self.assert_no_secrets(output)
        self.assertEqual(snapshot(self.live, self.tmp / "rt"), before)

    @unittest.skipUnless(os.name == "nt", "the dojo build is Windows-only")
    def test_build_refuses_a_tree_configure_did_not_make(self):
        layout_path = self.tmp / "layout-unconfigured.json"
        layout_path.write_text(json.dumps(self.layout), encoding="utf-8")
        result = subprocess.run(
            [PWSH, "-NoProfile", "-NonInteractive", "-File", str(SCRIPT.parent / "build.ps1"), "-Layout",
             str(layout_path)], capture_output=True, text=True, encoding="utf-8", timeout=300)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("run configure.ps1 first", result.stdout)
        self.assertEqual([p.name for p in (self.tmp / "rt" / "build").iterdir()], ["bin"])   # only the synthetic .dist

    def test_rejects_a_missing_marker(self):
        marker = Path(self.layout["roots"]["runtime"]) / "dojo.marker"
        hidden = marker.with_name("dojo.marker.hidden")
        marker.rename(hidden)
        try:
            code, report, _ = self.run_preflight(self.layout)
        finally:
            hidden.rename(marker)
        self.assertEqual(code, 1)
        self.assertIn("missing training marker", self.failures(report)["marker"])
        code, report, _ = self.run_preflight(self.changed(instance="other"))
        self.assertIn("does not mark instance", self.failures(report)["marker"])

    def test_refuses_a_live_install_it_cannot_identify(self):
        """The reviewer's probe: a misspelt production.core used to make the live core acceptable as roots.core."""
        layout = self.changed(production__core=(self.live / "typo-core").as_posix(), roots__core=self.live_core.as_posix())
        code, report, _ = self.run_preflight(layout)
        self.assertEqual(code, 1)
        failures = self.failures(report)
        self.assertIn("does not exist", failures["production core"])
        self.assertIn("does not name production.core", failures["production build"])
        cache = self.live / "build" / "CMakeCache.txt"
        with self.with_file(cache, None):
            code, report, _ = self.run_preflight(self.layout)
        self.assertIn("not the live build", self.failures(report)["production build"])
        for name in ("install_root", "build", "configs"):
            layout = copy.deepcopy(self.layout)
            del layout["production"][name]
            code, report, _ = self.run_preflight(layout)
            self.assertEqual(code, 1, name)
            self.assertIn(f"production {name}", self.failures(report))

    def test_rejects_writable_live_database_targets(self):
        code, report, output = self.run_preflight(self.changed(database__schemas__world="acore_world"))
        self.assertEqual(code, 1)
        self.assertIn("reuses a live schema name", self.failures(report)["database layout world"])
        code, report, output2 = self.run_preflight(self.changed(database__schemas__world="acore_world",
                                                                database__port=3306))
        self.assertEqual(code, 1)
        failures = self.failures(report)
        self.assertIn("writable live database target", failures["database layout world"])
        self.assertIn("is a live port", failures["database port"])
        code, report, output3 = self.run_preflight(self.changed(database__user=LIVE_USER, database__port=3306))
        self.assertEqual(code, 1)
        self.assertIn("live server's database user", self.failures(report)["database layout auth"])
        self.assert_no_secrets(output + output2 + output3)

    def test_the_dojo_database_is_its_own_instance(self):
        for port in (3306, 33060):
            code, report, _ = self.run_preflight(self.changed(database__port=port))
            self.assertEqual(code, 1, port)
            self.assertIn("own MySQL instance", self.failures(report)["database port"])
        layout = copy.deepcopy(self.layout)
        del layout["database"]["server"]
        code, report, _ = self.run_preflight(layout)
        self.assertIn("own MySQL instance", self.failures(report)["database server"])
        for root in ((self.live / "build" / "mysql").as_posix(), (self.live / "mind-data" / "db").as_posix(),
                     self.tmp.as_posix(), (self.source / "mysql").as_posix()):
            code, report, _ = self.run_preflight(self.changed(database__server__root=root))
            self.assertEqual(code, 1, root)
            self.assertIn("database server root", self.failures(report), root)
        code, report, _ = self.run_preflight(self.changed(database__server__basedir=(self.tmp / "nomysql").as_posix()))
        self.assertIn("database server binaries", self.failures(report))

    def test_checks_the_dojo_my_ini(self):
        root = Path(self.layout["database"]["server"]["root"])
        good = "\n".join(["[client]", "port=3306", "[mysqld]", f'datadir="{(root / "data").as_posix()}"',
                          f"port={TRAIN_PORT}", "bind-address=127.0.0.1", "mysqlx=OFF", "named-pipe=OFF",
                          "shared-memory=OFF", ""])
        with self.with_file(root / "my.ini", good):
            code, report, output = self.run_preflight(self.layout)
        self.assertEqual(self.failures(report), {}, output)
        checks = {c["check"]: c for c in report["checks"]}
        self.assertEqual(checks["database my.ini"]["status"], "ok")
        for old, new, words in (("port=13306", "port=3306", "port is"), ("bind-address=127.0.0.1", "bind-address=0.0.0.0",
                                "not loopback"), ("mysqlx=OFF", "mysqlx=ON", "mysqlx"),
                                ("named-pipe=OFF", "named-pipe=ON", "named-pipe"), ("/data", "/elsewhere", "datadir"),
                                ("shared-memory=OFF", "password=hunter2", "password")):
            with self.subTest(words), self.with_file(root / "my.ini", good.replace(old, new)):
                code, report, output = self.run_preflight(self.layout)
                self.assertEqual(code, 1)
                self.assertIn(words, self.failures(report)["database my.ini"])
                self.assertNotIn("hunter2", output)

    def test_training_configs_follow_the_rules(self):
        world = self.train_configs / "worldserver.conf"
        bots = self.train_configs / "modules" / "playerbots.conf"
        world_text = world.read_text(encoding="utf-8")
        bots_text = bots.read_text(encoding="utf-8")
        cases = [
            (world, world_text.replace("Rate.Health = 1", "Rate.Health = 2"), "rules worldserver.conf", "Rate.Health"),
            (world, world_text + "Rate.Haste = 2\n", "rules worldserver.conf", "not in the .dist"),
            (world, world_text.replace("StockOnly = 7", "StockOnly = 8"), "rules worldserver.conf", "not the stock"),
            (world, world_text.replace("StockOnly = 7\n", ""), "rules worldserver.conf", "compiled-in default"),
            (world, world_text.replace('BindIP = "127.0.0.1"', 'BindIP = "0.0.0.0"'), "rules worldserver.conf", "BindIP"),
            (world, world_text.replace('Ra.IP = "127.0.0.1"', 'Ra.IP = "0.0.0.0"'), "rules worldserver.conf", "Ra.IP"),
            (world, world_text.replace('AccountInstancesPerHour = "1000"', 'AccountInstancesPerHour = "5"'),
             "rules worldserver.conf", "AccountInstancesPerHour"),
            (bots, bots_text.replace('Playerbots.BotCheats = ""', 'Playerbots.BotCheats = "food"'),
             "rules modules/playerbots.conf", "BotCheats"),
            (bots, bots_text.replace("Playerbots.MaxRandomBots = 0", "Playerbots.MaxRandomBots = 500"),
             "rules modules/playerbots.conf", "MaxRandomBots"),
            (world, world_text.replace(f'TempDir = "{(self.runtime / "tmp").as_posix()}"', 'TempDir = ""'),
             "config TempDir", "not inside the dojo runtime"),
        ]
        for path, text, check, words in cases:
            self.assertNotEqual(text, path.read_text(encoding="utf-8"), words)
            with self.subTest(words), self.with_file(path, text):
                code, report, output = self.run_preflight(self.layout)
                self.assertEqual(code, 1)
                self.assertIn(words, self.failures(report).get(check, ""), output)
        dist = self.dist_configs / "worldserver.conf.dist"
        with self.with_file(dist, None):
            code, report, _ = self.run_preflight(self.layout)
        self.assertIn("cannot be verified", self.failures(report)["rules worldserver.conf"])
        drifted = dist.read_text(encoding="utf-8").replace("Rate.Mana = 1", "Rate.Mana = 3")
        with self.with_file(dist, drifted):
            code, report, _ = self.run_preflight(self.layout)
        self.assertIn("the .dist says", self.failures(report)["rules worldserver.conf"])

    def test_a_layout_s_rules_overlay_admits_only_its_reviewed_values(self):
        world = self.train_configs / "worldserver.conf"
        text = world.read_text(encoding="utf-8")
        at_90 = text.replace("MaxPlayerLevel = 80", "MaxPlayerLevel = 90")
        self.assertNotEqual(at_90, text)
        lifted = {**self.layout, "rules_overlay": "brc-foundation"}
        with self.with_file(world, at_90):
            code, report, output = self.run_preflight(self.layout)
            self.assertEqual(code, 1)
            self.assertIn("MaxPlayerLevel", self.failures(report).get("rules worldserver.conf", ""), output)
            code, report, output = self.run_preflight(lifted)
            self.assertEqual(self.failures(report), {}, output)
            self.assertEqual(code, 0, output)
            code, report, output = self.run_preflight({**self.layout, "rules_overlay": "nope"})
            self.assertEqual(code, 1)
            self.assertIn("nope", self.failures(report).get("rules overlay", ""), output)
        code, report, output = self.run_preflight(lifted)
        self.assertIn("MaxPlayerLevel", self.failures(report).get("rules worldserver.conf", ""), output)
        rules = self.source / "scripts" / "dojo" / "training-rules.json"
        original = json.loads(rules.read_text(encoding="utf-8"))
        for name, edit, words in (
                ("no reason", {"MaxPlayerLevel": {"value": "90"}}, "reason"),
                ("isolation key", {"MaxPlayerLevel": {"value": "90", "why": "cap"},
                                   "Ra.Port": {"value": "1", "why": "x"}}, "isolation"),
                ("empty", {}, "no keys")):
            data = json.loads(json.dumps(original))
            data["overlays"]["brc-foundation"]["files"]["worldserver.conf"] = edit
            with self.subTest(name), self.with_file(world, at_90), self.with_file(rules, json.dumps(data)):
                code, report, output = self.run_preflight(lifted)
                self.assertEqual(code, 1)
                self.assertIn(words, self.failures(report).get("rules overlay", ""), output)
        for bad in ("Two Words", 7):
            with self.subTest(bad=bad):
                code, report, output = self.run_preflight({**self.layout, "rules_overlay": bad})
                self.assertIn("rules_overlay", self.failures(report).get("rules overlay", ""), output)

    def test_the_stimulus_overlay_fills_mod_leeroy_s_identity_and_never_with_live_s(self):
        world = self.train_configs / "worldserver.conf"
        at_90 = world.read_text(encoding="utf-8").replace("MaxPlayerLevel = 80", "MaxPlayerLevel = 90")
        leeroy = self.train_configs / "modules" / "mod_leeroy.conf"
        live = self.live_configs / "modules" / "mod_leeroy.conf"
        free = free_ports(1)[0]
        stim = {**self.changed(ports__leeroy=free), "rules_overlay": "brc-foundation-stim"}

        def trained(enable="1", owner="1001", guild="42"):
            return (f"Leeroy.Enable = {enable}\nLeeroy.HumanGuid = {owner}\nLeeroy.GuildId = {guild}\n"
                    f"Leeroy.Bridge.Host = 127.0.0.1\nLeeroy.Bridge.Port = {free}\n")

        def identity(report):
            return [(c["status"], c["detail"]) for c in report["checks"] if c["check"] == "config Leeroy identity"]

        with self.with_file(world, at_90), self.with_file(live, "Leeroy.Enable = 1\nLeeroy.HumanGuid = 2002\nLeeroy.GuildId = 9\n"):
            with self.with_file(leeroy, trained()):
                code, report, output = self.run_preflight(stim)
                self.assertEqual(self.failures(report), {}, output)
                self.assertEqual(code, 0, output)
                self.assertEqual([status for status, _ in identity(report)], ["ok"], output)
            # mod-leeroy off (the synthetic guild's preparation boot, before provision fills it) runs nothing of it
            with self.with_file(leeroy, trained(enable="0", owner="0", guild="0")):
                code, report, output = self.run_preflight(stim)
                self.assertEqual(self.failures(report), {}, output)
                self.assertEqual(identity(report), [], output)
            for layout, text, words in ((stim, trained(owner="2002"), "live install's Leeroy.HumanGuid"),
                                        (stim, trained(guild="9"), "live install's Leeroy.GuildId"),
                                        (self.changed(ports__leeroy=free), trained(owner="2002"),
                                         "live install's Leeroy.HumanGuid"),
                                        (stim, trained(owner="0"), "Leeroy.HumanGuid is not filled"),
                                        (stim, trained(enable="true"), "Leeroy.Enable")):
                with self.subTest(text=text, overlay=layout.get("rules_overlay")), self.with_file(leeroy, text):
                    code, report, output = self.run_preflight(layout)
                    self.assertEqual(code, 1, output)
                    self.assertIn(words, self.failures(report).get("config Leeroy identity", ""), output)
        rules = self.source / "scripts" / "dojo" / "training-rules.json"
        original = json.loads(rules.read_text(encoding="utf-8"))
        for name, edit, words in (
                ("fill in a rule file", lambda f: f["worldserver.conf"].update(
                    MaxPlayerLevel={"fill": "fixture-owner", "why": "x"}), "may be filled"),
                ("literal identity", lambda f: f["modules/mod_leeroy.conf"].update(
                    {"Leeroy.HumanGuid": {"value": "1001", "why": "x"}}), "must be filled"),
                ("value beside its fill", lambda f: f["modules/mod_leeroy.conf"].update(
                    {"Leeroy.HumanGuid": {"value": "1001", "fill": "fixture-owner", "why": "x"}}), "must be filled"),
                ("wrong marker", lambda f: f["modules/mod_leeroy.conf"].update(
                    {"Leeroy.GuildId": {"fill": "fixture-owner", "why": "x"}}), "must be filled"),
                ("bridge", lambda f: f["modules/mod_leeroy.conf"].update(
                    {"Leeroy.Bridge.Port": {"value": "7878", "why": "x"}}), "isolation"),
                ("on without both", lambda f: f["modules/mod_leeroy.conf"].pop("Leeroy.GuildId"), "both"),
                ("other module", lambda f: f.update({"modules/mod_other.conf": {"X": {"value": "1", "why": "x"}}}),
                 "do not cover")):
            data = json.loads(json.dumps(original))
            edit(data["overlays"]["brc-foundation-stim"]["files"])
            with self.subTest(name), self.with_file(world, at_90), self.with_file(rules, json.dumps(data)):
                code, report, output = self.run_preflight(stim)
                self.assertEqual(code, 1)
                self.assertIn(words, self.failures(report).get("rules overlay", ""), output)

    def test_the_sota_switch_off_overlay_admits_only_the_control_s_switch(self):
        """#593 review r2, Codex P1: the SotA switch-off control boots through this preflight with its reviewed overlay;
        without it the same configuration is refused, naming the switch, and with it the stock value is refused."""
        bots = self.train_configs / "modules" / "playerbots.conf"
        dist = self.dist_configs / "modules" / "playerbots.conf.dist"
        key = "Playerbots.SotaTactics"
        original_conf = bots.read_text(encoding="utf-8")
        control = {**self.layout, "rules_overlay": "sota-switch-off"}
        with self.with_file(dist, dist.read_text(encoding="utf-8") + f"{key} = 1\n"):
            with self.with_file(bots, original_conf + f"{key} = 0\n"):
                code, report, output = self.run_preflight(self.layout)
                self.assertEqual(code, 1, output)
                self.assertIn(key, self.failures(report).get("rules modules/playerbots.conf", ""), output)
                code, report, output = self.run_preflight(control)
                self.assertEqual(self.failures(report), {}, output)
                self.assertEqual(code, 0, output)
            with self.with_file(bots, original_conf + f"{key} = 1\n"):
                code, report, output = self.run_preflight(self.layout)
                self.assertEqual(code, 0, output)
                code, report, output = self.run_preflight(control)
                self.assertEqual(code, 1, output)
                self.assertIn(key, self.failures(report).get("rules modules/playerbots.conf", ""), output)

    def test_the_dungeon_gate_overlay_admits_the_cap_the_pool_and_g1_s_logging_together(self):
        """brc-dojo-gate D1 and 2c (both Cataclysm gates): the sets' realm runs at cap 90 with 20 add-class accounts for
        dungeon-clear's parties, and writes G1's warnings to Errors.log (PM ruling 2026-12-22). Without the overlay
        the cap and the pool are refused; under it, a pool left at the training 0 or the stock logging is refused."""
        stock = {"Appender.Errors": "2,2,0,Errors.log,w", "Logger.root": "2,Console Server",
                 "Logger.server": "4,Console Server", "Logger.mmaps": "4,Server", "Logger.module": "4,Console Server",
                 "Logger.spells.scripts": "2,Console Errors"}
        gate_logging = {"Appender.Errors": "2,3,0,Errors.log,w", "Logger.root": "3,Console Server Errors",
                        "Logger.server": "4,Console Server Errors", "Logger.mmaps": "4,Server Errors",
                        "Logger.module": "4,Console Server Errors", "Logger.spells.scripts": "3,Console Errors"}
        dist = self.dist_configs / "worldserver.conf.dist"
        world = self.train_configs / "worldserver.conf"
        bots = self.train_configs / "modules" / "playerbots.conf"
        dist_text, world_text = dist.read_text(encoding="utf-8"), world.read_text(encoding="utf-8")
        bots_text = bots.read_text(encoding="utf-8")
        lines = lambda values: "".join(f'{k} = "{v}"\n' for k, v in values.items())
        at_90 = world_text.replace("MaxPlayerLevel = 80", "MaxPlayerLevel = 90")
        gate_world = at_90 + lines(gate_logging)
        pooled = bots_text.replace("Playerbots.AddClassAccountPoolSize = 0", "Playerbots.AddClassAccountPoolSize = 20")
        self.assertNotEqual(at_90, world_text)
        self.assertNotEqual(pooled, bots_text)
        gate = {**self.layout, "rules_overlay": "dungeon-gate"}
        with self.with_file(dist, dist_text + lines(stock)):
            with self.with_file(world, at_90 + lines(stock)), self.with_file(bots, pooled):
                code, report, output = self.run_preflight(self.layout)
                self.assertEqual(code, 1, output)
                self.assertIn("MaxPlayerLevel", self.failures(report).get("rules worldserver.conf", ""), output)
                self.assertIn("Playerbots.AddClassAccountPoolSize",
                              self.failures(report).get("rules modules/playerbots.conf", ""), output)
            with self.with_file(world, gate_world), self.with_file(bots, pooled):
                code, report, output = self.run_preflight(gate)
                self.assertEqual(self.failures(report), {}, output)
                self.assertEqual(code, 0, output)
            with self.with_file(world, at_90 + lines(stock)), self.with_file(bots, pooled):
                code, report, output = self.run_preflight(gate)
                self.assertEqual(code, 1, output)
                detail = self.failures(report).get("rules worldserver.conf", "")
                self.assertTrue(any(k in detail for k in gate_logging), output)
            with self.with_file(world, gate_world):
                code, report, output = self.run_preflight(gate)
                self.assertEqual(code, 1, output)
                self.assertIn("Playerbots.AddClassAccountPoolSize",
                              self.failures(report).get("rules modules/playerbots.conf", ""), output)

    CLEAR, REST = "modules/mod_dungeon_clear.conf", {
        "DungeonClear.RestManaPct": "0", "DungeonClear.RestHealthPct": "0", "DungeonClear.SmartRest": "0",
        "DungeonClear.TestRun.PauseGraceS": "60"}

    def rest_checks(self, overlay, realm, dist=None):
        """What preflight says of the rest keys in a realm's file with these lines: a status and a detail each."""
        text = lambda values: "".join(f"{key} = {value}\n" for key, value in values.items())
        layout = {**self.layout, **({"rules_overlay": overlay} if overlay else {})}
        with self.with_file(self.dist_configs / (self.CLEAR + ".dist"), text(self.REST) if dist is None else dist), \
                self.with_file(self.train_configs / self.CLEAR, text(realm) if isinstance(realm, dict) else realm):
            _, report, output = self.run_preflight(layout)
        return [(c["status"], c["detail"]) for c in report["checks"] if c["check"] == f"rest {self.CLEAR}"], output

    def like_live(self, live=None, realm=None, overlay="like-live", rules=None):
        """preflight over a realm provisioned as live is, with these keys changed on live or the realm (None: gone)."""
        as_live = {"worldserver.conf": {"MapUpdate.Threads": "4"},
                   "modules/playerbots.conf": {"Playerbots.BotCheats": "food,taxi,raid",
                                               "Playerbots.AutoGearQualityLimit": "4",
                                               "Playerbots.AutoGreaterBlessings": "1"},
                   self.CLEAR: {"DungeonClear.RestManaPct": "0", "DungeonClear.RestHealthPct": "0",
                                "DungeonClear.SmartRest": "1"}}
        logging = {"Appender.Errors": "2,3,0,Errors.log,w", "Logger.root": "3,Console Server Errors",
                   "Logger.server": "4,Console Server Errors", "Logger.mmaps": "4,Server Errors",
                   "Logger.module": "4,Console Server Errors", "Logger.spells.scripts": "3,Console Errors"}

        def put(text, values):
            values = dict(values)
            out = [line for line in text.splitlines()
                   if line.split("=")[0].strip() not in values or line.lstrip().startswith("#")]
            return "\n".join(out + [f'{k} = "{v}"' for k, v in values.items() if v is not None]) + "\n"

        free = free_ports(1)[0]
        text = lambda path: path.read_text(encoding="utf-8") if path.exists() else ""  # noqa: E731
        with contextlib.ExitStack() as files:
            for name, values in as_live.items():
                base = self.train_configs / name
                own = {**({**logging, "MaxPlayerLevel": "90"} if name == "worldserver.conf" else {}),
                       **({"Playerbots.AddClassAccountPoolSize": "20"} if name == "modules/playerbots.conf" else {}),
                       **(self.REST if name == self.CLEAR else {}), **values}
                stock = {**dict.fromkeys(logging, "stock"), "MapUpdate.Threads": "1"}
                if name != "worldserver.conf":
                    stock = self.REST if name == self.CLEAR else {"Playerbots.AutoGearQualityLimit": "3",
                                                                  "Playerbots.AutoGreaterBlessings": "2"}
                dist = self.dist_configs / (name + ".dist")
                files.enter_context(self.with_file(dist, put(text(dist), stock)))
                files.enter_context(self.with_file(base, put(text(base), {
                    **own, **{k: v for k, v in (realm or {}).items() if k in own}})))
                there = self.live_configs / name
                files.enter_context(self.with_file(there, put(text(there), {
                    **values, **{k: v for k, v in (live or {}).items() if k in values}})))
            files.enter_context(self.with_file(self.live_configs / "modules" / "mod_leeroy.conf",
                                               "Leeroy.Enable = 1\nLeeroy.HumanGuid = 2002\nLeeroy.GuildId = 9\n"))
            files.enter_context(self.with_file(
                self.train_configs / "modules" / "mod_leeroy.conf",
                "Leeroy.Enable = 1\nLeeroy.HumanGuid = 1001\nLeeroy.GuildId = 42\n"
                f"Leeroy.Bridge.Host = 127.0.0.1\nLeeroy.Bridge.Port = {free}\n"))
            if rules is not None:
                path = self.source / "scripts" / "dojo" / "training-rules.json"
                data = json.loads(path.read_text(encoding="utf-8"))
                rules(data["overlays"])
                files.enter_context(self.with_file(path, json.dumps(data)))
            return self.run_preflight({**self.changed(ports__leeroy=free), "rules_overlay": overlay})

    def test_the_like_live_overlay_holds_its_listed_keys_to_live_s_values_of_now(self):
        code, report, output = self.like_live()
        self.assertEqual(self.failures(report), {}, output)
        self.assertEqual(code, 0, output)
        for key, value, check in (("MapUpdate.Threads", "6", "rules worldserver.conf"),
                                  ("Playerbots.BotCheats", "food", "rules modules/playerbots.conf"),
                                  ("DungeonClear.SmartRest", "0", f"rest {self.CLEAR}")):
            for where in ("live", "realm"):
                with self.subTest(key=key, changed=where):
                    code, report, output = self.like_live(**{where: {key: value}})
                    self.assertEqual(code, 1, output)
                    self.assertIn(key, self.failures(report).get(check, ""), output)
        with self.subTest("live does not say it"):
            code, report, output = self.like_live(live={"MapUpdate.Threads": None})
            self.assertEqual(code, 1, output)
            self.assertIn("MapUpdate.Threads 0 times", self.failures(report).get("rules overlay", ""), output)
        self.assert_no_secrets(output)

    def test_only_the_like_live_overlay_runs_map_threads_or_reads_live(self):
        code, report, output = self.like_live(overlay="dungeon-gate")
        self.assertEqual(code, 1, output)
        self.assertIn("MapUpdate.Threads", "".join(self.failures(report)), output)
        world = "worldserver.conf"
        for name, overlay, edit, words in (
                ("typed in", "like-live", lambda o: o["like-live"]["files"][world].update(
                    {"MapUpdate.Threads": {"value": "4", "why": "x"}}), "must be read from live"),
                ("another key", "like-live", lambda o: o["like-live"]["files"][world].update(
                    {"MaxPlayerLevel": {"from": "live", "why": "x"}}), "is not read from live"),
                ("an identity", "like-live", lambda o: o["like-live"]["files"]["modules/mod_leeroy.conf"].update(
                    {"Leeroy.HumanGuid": {"from": "live", "why": "x"}}), "is not read from live"),
                ("another overlay", "dungeon-gate", lambda o: o["dungeon-gate"]["files"][world].update(
                    {"MapUpdate.Threads": {"from": "live", "why": "x"}}), "is not read from live"),
                ("another overlay's value", "dungeon-gate", lambda o: o["dungeon-gate"]["files"][world].update(
                    {"MapUpdate.Threads": {"value": "4", "why": "x"}}), "only like-live sets MapUpdate.Threads")):
            with self.subTest(name):
                code, report, output = self.like_live(overlay=overlay, rules=edit)
                self.assertEqual(code, 1, output)
                self.assertIn(words, self.failures(report).get("rules overlay", ""), output)

    def test_a_gate_s_realm_file_holds_the_overlay_s_mana_and_the_stock_of_the_other_rest_keys(self):
        """PM 2026-12-25 03:58: a wrong value costs seconds here, and the stimuli and a whole run later."""
        mana, health, smart, pause = self.REST
        right = {**self.REST, mana: "65"}
        found, output = self.rest_checks("dungeon-gate", right)
        self.assertEqual([status for status, _ in found], ["ok"] * 4, output)
        for key, value, want in ((mana, "0", "65"), (health, "85", "0"), (smart, "1", "0"), (pause, "300", "60")):
            with self.subTest(key=key):
                found, output = self.rest_checks("dungeon-gate", {**right, key: value})
                [detail] = [detail for status, detail in found if status == "FAIL"] or [""]
                self.assertIn(f"{key} is '{value}', not", detail, output)
                self.assertIn(f"'{want}'", detail)

    def test_every_world_of_the_patrol_scenarios_starts_on_a_file_this_lets_through(self):
        """#828's review, C-1: their runner wrote 300 into the file, and no world could start. The runner's tests answer
        for this script; here it reads each file itself, as it stood when the runner asked."""
        right = {**self.REST, "DungeonClear.RestManaPct": "65"}
        session = test_patrolrez_run.SessionTest()
        session.setUp()
        try:
            session.conf.write_text("".join(f"{key} = {value}\n" for key, value in right.items()), encoding="utf-8")
            session.scenarios()
        finally:
            session.doCleanups()
        self.assertGreater(len(session.files), 1)  # the check before the run, and the world's start
        for text in sorted(set(session.files)):
            found, output = self.rest_checks("dungeon-gate", text)
            self.assertEqual([status for status, _ in found], ["ok"] * 4, output)

    def test_a_rest_key_the_core_would_read_otherwise_is_refused(self):
        """The core takes the first of two lines, and knows a key by its exact case alone."""
        lines = "".join(f"{key} = {value}\n" for key, value in {**self.REST, "DungeonClear.RestManaPct": "65"}.items())
        for key in self.REST:
            line = next(line for line in lines.splitlines(True) if line.startswith(key + " "))
            for name, text, words in (("twice", line + lines, "stands 2 times"),
                                      ("another case", lines.replace(key, key.lower()), "is missing"),
                                      ("both cases", lines + line.lower(), "stands 2 times"),
                                      ("missing", lines.replace(line, ""), "is missing"),
                                      ("a comment", lines.replace(line, "# " + line), "is missing")):
                with self.subTest(key=key, name=name):
                    found, output = self.rest_checks("dungeon-gate", text)
                    [detail] = [detail for status, detail in found if status == "FAIL"] or [""]
                    self.assertIn(f"{key} {words}", detail, output)

    def test_a_realm_without_a_gate_s_overlay_gets_a_note_and_still_starts(self):
        """`realm poison` sets SmartRest for its rest case right before its own start, which runs the preflight."""
        found, output = self.rest_checks(None, {**self.REST, "DungeonClear.SmartRest": "1"})
        self.assertEqual([status for status, _ in found], ["ok", "ok", "note", "ok"], output)
        self.assertIn("DungeonClear.SmartRest is '1', not", found[2][1])
        self.assertIn("realm poison", found[2][1])
        self.assertIn("realm provision", found[2][1])
        found, output = self.rest_checks(None, {**self.REST, "DungeonClear.RestManaPct": "65"})
        self.assertEqual([status for status, _ in found], ["note", "ok", "ok", "ok"], output)
        self.assertNotIn("realm poison", found[0][1])

    def test_a_realm_whose_dungeon_clear_file_is_not_there_yet_gets_a_note_under_a_gate_alone(self):
        self.assertEqual([status for status, _ in self.rest_checks("dungeon-gate", None)[0]], ["note"])
        self.assertEqual(self.rest_checks(None, None)[0], [])

    def test_a_dist_that_does_not_say_the_stock_value_verifies_nothing(self):
        right = {**self.REST, "DungeonClear.RestManaPct": "65"}
        found, output = self.rest_checks("dungeon-gate", right, dist="DungeonClear.RestManaPct = 0\n")
        self.assertEqual([status for status, _ in found], ["ok", "FAIL", "FAIL", "FAIL"], output)
        self.assertIn("the .dist has no DungeonClear.RestHealthPct", found[1][1])

    def test_an_extra_file_is_taken_by_its_exact_name(self):
        rules = self.source / "scripts" / "dojo" / "training-rules.json"
        data = json.loads(rules.read_text(encoding="utf-8"))
        data["overlays"]["dungeon-gate"]["files"]["modules/Mod_Dungeon_Clear.conf"] = {
            "DungeonClear.RestManaPct": {"value": "65", "why": "x"}}
        with self.with_file(rules, json.dumps(data)):
            _, report, output = self.run_preflight({**self.layout, "rules_overlay": "dungeon-gate"})
        detail = " ".join(c["detail"] for c in report["checks"] if c["check"] == "rules overlay")
        self.assertIn("names modules/Mod_Dungeon_Clear.conf, which the rules do not cover", detail, output)

    def test_an_overlay_sets_no_other_key_of_dungeon_clear(self):
        rules = self.source / "scripts" / "dojo" / "training-rules.json"
        original = json.loads(rules.read_text(encoding="utf-8"))
        for key in ("DungeonClear.SmartRest", "DungeonClear.TestRun.DriverAccount", "dungeonclear.restmanapct"):
            data = json.loads(json.dumps(original))
            data["overlays"]["dungeon-gate"]["files"].setdefault("modules/mod_dungeon_clear.conf", {})[key] = {
                "value": "1", "why": "x"}
            with self.subTest(key=key), self.with_file(rules, json.dumps(data)):
                _, report, output = self.run_preflight({**self.layout, "rules_overlay": "dungeon-gate"})
                detail = " ".join(c["detail"] for c in report["checks"]
                                  if c["check"] == "rules overlay" and c["status"] == "FAIL")
                self.assertIn(f"{key} in modules/mod_dungeon_clear.conf is no key an overlay may set", detail, output)

    def test_the_r8_trace_overlay_admits_the_engine_trace_only_beside_dungeon_gate_s_keys(self):
        """The R8 capture's realm (PM ruling 2026-12-23): dungeon-gate's realm plus the playerbots engine trace,
        Logger.playerbots at debug and LogInGroupOnly 0. The trace is refused with no overlay and under the gate's;
        under its own overlay it boots, and dungeon-gate's keys are still required."""
        stock = {"Appender.Errors": "2,2,0,Errors.log,w", "Logger.root": "2,Console Server",
                 "Logger.server": "4,Console Server", "Logger.mmaps": "4,Server", "Logger.module": "4,Console Server",
                 "Logger.spells.scripts": "2,Console Errors"}
        gate_logging = {"Appender.Errors": "2,3,0,Errors.log,w", "Logger.root": "3,Console Server Errors",
                        "Logger.server": "4,Console Server Errors", "Logger.mmaps": "4,Server Errors",
                        "Logger.module": "4,Console Server Errors", "Logger.spells.scripts": "3,Console Errors"}
        dist = self.dist_configs / "worldserver.conf.dist"
        bot_dist = self.dist_configs / "modules" / "playerbots.conf.dist"
        world = self.train_configs / "worldserver.conf"
        bots = self.train_configs / "modules" / "playerbots.conf"
        dist_text, world_text = dist.read_text(encoding="utf-8"), world.read_text(encoding="utf-8")
        bot_dist_text, bots_text = bot_dist.read_text(encoding="utf-8"), bots.read_text(encoding="utf-8")
        lines = lambda values: "".join(f'{k} = "{v}"\n' for k, v in values.items())
        at_90 = world_text.replace("MaxPlayerLevel = 80", "MaxPlayerLevel = 90")
        traced, count = re.subn(r"^Logger\.playerbots\s*=.*$", 'Logger.playerbots = "5,Playerbots"', at_90, flags=re.M)
        self.assertEqual(count, 1)
        pooled = bots_text.replace("Playerbots.AddClassAccountPoolSize = 0", "Playerbots.AddClassAccountPoolSize = 20")
        every_bot = pooled + "Playerbots.LogInGroupOnly = 0\n"
        self.assertNotEqual(pooled, bots_text)
        gate = {**self.layout, "rules_overlay": "dungeon-gate"}
        capture = {**self.layout, "rules_overlay": "tott-r8-trace"}
        refused = lambda report: " ".join(c["detail"] for c in report["checks"] if c["status"] == "FAIL")
        with self.with_file(dist, dist_text + lines(stock)), \
                self.with_file(bot_dist, bot_dist_text + "Playerbots.LogInGroupOnly = 1\n"):
            with self.with_file(world, traced + lines(gate_logging)), self.with_file(bots, every_bot):
                for layout in (self.layout, gate):
                    with self.subTest(overlay=layout.get("rules_overlay")):
                        code, report, output = self.run_preflight(layout)
                        self.assertEqual(code, 1, output)
                        self.assertIn("Logger.playerbots is '5,Playerbots'", refused(report), output)
                        self.assertIn("Playerbots.LogInGroupOnly", refused(report), output)
                code, report, output = self.run_preflight(capture)
                self.assertEqual(self.failures(report), {}, output)
                self.assertEqual(code, 0, output)
            for name, world_now, bots_now, words in (
                    ("no trace", at_90 + lines(gate_logging), every_bot, "Logger.playerbots"),
                    ("grouped only", traced + lines(gate_logging), pooled, "Playerbots.LogInGroupOnly"),
                    ("stock logging", traced + lines(stock), every_bot, "Logger.root")):
                with self.subTest(name), self.with_file(world, world_now), self.with_file(bots, bots_now):
                    code, report, output = self.run_preflight(capture)
                    self.assertEqual(code, 1, output)
                    self.assertIn(words, refused(report), output)

    def test_optional_stock_setting_is_checked_when_present(self):
        bot_conf = self.train_configs / "modules" / "playerbots.conf"
        bot_dist = self.dist_configs / "modules" / "playerbots.conf.dist"
        original_conf = bot_conf.read_text(encoding="utf-8")
        original_dist = bot_dist.read_text(encoding="utf-8")
        key = "Playerbots.EnablePeriodicOnlineOffline"
        for actual, stock, expected in ((None, None, 0), ("0", "0", 0),
                                        (None, "0", 1), ("1", "1", 1), ("0", None, 1)):
            with self.subTest(actual=actual, stock=stock), \
                 self.with_file(bot_conf, original_conf + (f"{key} = {actual}\n" if actual is not None else "")), \
                 self.with_file(bot_dist, original_dist + (f"{key} = {stock}\n" if stock is not None else "")):
                code, report, output = self.run_preflight(self.layout)
                self.assertEqual(code, expected, output)
                if expected:
                    self.assertIn(key, self.failures(report)["rules modules/playerbots.conf"])

    def test_mod_dojo_names_this_instance_and_a_pinned_scenario(self):
        path = self.train_configs / "modules" / "mod_dojo.conf"
        text = path.read_text(encoding="utf-8")
        with self.with_file(path, text.replace('Dojo.Instance = "t1"', 'Dojo.Instance = "t2"')):
            code, report, _ = self.run_preflight(self.layout)
        self.assertIn("not the layout's instance", self.failures(report)["config Dojo.Instance"])
        manifest = self.source / "dojo" / "scenarios" / "s.json"
        sha = "a" * 64
        pinned = text.replace('Dojo.Scenario.Manifest = ""', f'Dojo.Scenario.Manifest = "{manifest.as_posix()}"').replace(
            'Dojo.Scenario.Sha256 = ""', f'Dojo.Scenario.Sha256 = "{sha}"')
        with self.with_file(manifest, "{}"), self.with_file(manifest.with_suffix(".sha256"), f"{sha}  s.json\n"), \
                self.with_file(path, pinned):
            code, report, output = self.run_preflight(self.layout)
            self.assertEqual(self.failures(report), {}, output)
            with self.with_file(manifest.with_suffix(".sha256"), f"{'b' * 64}  s.json\n"):
                code, report, _ = self.run_preflight(self.layout)
            self.assertIn("records", self.failures(report)["config Dojo.Scenario.Sha256"])
            with self.with_file(path, pinned.replace(sha, sha.upper())):
                code, report, _ = self.run_preflight(self.layout)
            self.assertIn("hex", self.failures(report)["config Dojo.Scenario.Sha256"])
        outside = self.live / "s.json"
        with self.with_file(outside, "{}"), self.with_file(path, pinned.replace(manifest.as_posix(), outside.as_posix())):
            code, report, _ = self.run_preflight(self.layout)
        self.assertIn("inside the source or data root", self.failures(report)["config Dojo.Scenario.Manifest"])

    def test_reads_the_live_playerbots_database(self):
        bots = self.train_configs / "modules" / "playerbots.conf"
        text = bots.read_text(encoding="utf-8")
        with self.with_file(bots, text.replace(f";{TRAIN_PORT};", ";3306;").replace("dojo_playerbots", "acore_playerbots")):
            code, report, output = self.run_preflight(self.layout)
        self.assertEqual(code, 1)
        self.assertIn("writable live database target",
                      self.failures(report)["database training modules/playerbots.conf PlayerbotsDatabaseInfo"])
        self.assert_no_secrets(output)

    def test_refuses_when_the_live_targets_cannot_be_read(self):
        """The reviewer's probe: no readable production.configs and no production.databases let acore_world pass."""
        conf = self.train_configs / "worldserver.conf"
        original = conf.read_text(encoding="utf-8")
        layout = self.changed(database__schemas__world="acore_world")
        layout["production"]["configs"] = (self.live / "no-such-configs").as_posix()
        layout["production"]["databases"] = []
        with self.with_file(conf, original.replace("dojo_world", "acore_world")):
            code, report, output = self.run_preflight(layout)
        self.assertEqual(code, 1)
        failures = self.failures(report)
        self.assertIn("database live targets", failures)
        self.assertIn("production configs", failures)
        pipe = f'WorldDatabaseInfo = ".;MySQL;{LIVE_USER};{LIVE_PW};acore_world"\n'
        live_world = self.live_configs / "worldserver.conf"
        live_original = live_world.read_text(encoding="utf-8")
        with self.with_file(live_world, live_original.replace(f"WorldDatabaseInfo     = {db(LIVE_USER, LIVE_PW, 'acore_world')}\n", pipe)):
            code, report, output2 = self.run_preflight(self.layout)
        self.assertEqual(code, 1)
        self.assertIn("cannot be read", self.failures(report)["database production worldserver.conf WorldDatabaseInfo"])
        self.assert_no_secrets(output + output2)

    def test_this_machine_by_any_name_is_the_live_server(self):
        """The reviewer's probe: the host name (or a LAN address of this machine) with acore_world used to pass."""
        names = [socket.gethostname()]
        try:
            names += [a for a in socket.gethostbyname_ex(socket.gethostname())[2] if not a.startswith("127.")][:1]
        except OSError:
            pass
        for host in names + ["localhost", "127.0.0.2", "[::1]"]:
            code, report, _ = self.run_preflight(self.changed(database__schemas__world="acore_world",
                                                              database__host=host))
            self.assertEqual(code, 1, host)
            self.assertIn("database layout world", self.failures(report), host)
        code, report, _ = self.run_preflight(self.changed(database__host="192.0.2.1"))
        self.assertIn("not on loopback", self.failures(report)["database layout auth"])
        conf = self.train_configs / "worldserver.conf"
        original = conf.read_text(encoding="utf-8")
        with self.with_file(conf, original.replace(f'"127.0.0.1;{TRAIN_PORT};{TRAIN_USER};{TRAIN_PW};dojo_characters"',
                                                   f'"{socket.gethostname()};3306;{TRAIN_USER};{TRAIN_PW};acore_characters"')):
            code, report, output = self.run_preflight(self.layout)
        self.assertEqual(code, 1)
        self.assertIn("database training worldserver.conf CharacterDatabaseInfo", self.failures(report))
        self.assert_no_secrets(output)

    def test_rejects_a_live_target_in_the_training_config(self):
        conf = self.train_configs / "worldserver.conf"
        original = conf.read_text(encoding="utf-8")
        with self.with_file(conf, original.replace("dojo_characters", "acore_characters")):
            code, report, output = self.run_preflight(self.layout)
        self.assertEqual(code, 1)
        failures = self.failures(report)
        self.assertIn("reuses a live schema name", failures["database training worldserver.conf CharacterDatabaseInfo"])
        live = original.replace(f";{TRAIN_PORT};{TRAIN_USER};{TRAIN_PW};dojo_characters", f";3306;{TRAIN_USER};{TRAIN_PW};acore_characters")
        with self.with_file(conf, live):
            code, report, output2 = self.run_preflight(self.layout)
        self.assertIn("writable live database target",
                      self.failures(report)["database training worldserver.conf CharacterDatabaseInfo"])
        self.assert_no_secrets(output + output2)

    def test_checks_the_harness_test_env(self):
        """realm pb-acceptance's test_env overrides the training config for the harness run: it may name only the
        dojo instance's three harness schemas and the reviewed run settings, and must name all of them."""
        path = self.runtime / "secrets" / "test_env"

        def info(schema, port=TRAIN_PORT, host="127.0.0.1", user=TRAIN_USER):
            return f"{host};{port};{user};{TRAIN_PW};{schema}"
        login = f"AC_LOGIN_DATABASE_INFO={info('dojo_auth_pbtest')}"
        characters = f"AC_CHARACTER_DATABASE_INFO={info('dojo_characters_pbtest')}"
        good = "\n".join(["# harness", login, characters,
                          f"AC_PLAYERBOTS_DATABASE_INFO={info('dojo_playerbots_pbtest')}",
                          "AC_UPDATES_ENABLE_DATABASES=3", "AC_PLAYERBOTS_ADD_CLASS_ACCOUNT_POOL_SIZE=50", ""])
        with self.with_file(path, good):
            code, report, output = self.run_preflight(self.layout)
        self.assertEqual(self.failures(report), {}, output)
        self.assertEqual(code, 0)
        self.assertIn("harness test_env", {c["check"] for c in report["checks"] if c["status"] == "ok"})
        cases = [
            (login, f"AC_LOGIN_DATABASE_INFO={info('acore_auth', port=3306)}", "writable live database target"),
            (login, f"AC_LOGIN_DATABASE_INFO={info('dojo_auth_pbtest', host='192.0.2.1')}", "not on loopback"),
            (login, f"AC_LOGIN_DATABASE_INFO={info('dojo_auth')}", "not the harness schema dojo_auth_pbtest"),
            (login, f"AC_LOGIN_DATABASE_INFO={info('dojo_auth_pbtest', port=3306, user=LIVE_USER)}",
             "live server's database user"),
            (characters, "", "AC_CHARACTER_DATABASE_INFO is missing"),
            ("AC_UPDATES_ENABLE_DATABASES=3", "AC_UPDATES_ENABLE_DATABASES=7", "would update the shared world schema"),
            ("# harness", "AC_WORLD_SERVER_PORT=8085", "not a reviewed harness setting"),
            # A malformed line is refused without echoing it: it could be a whole database string with its password.
            ("# harness", info("dojo_auth_pbtest"), "a line without '='"),
            ("# harness", f"x{TRAIN_PW}=1", "not an environment variable name"),
        ]
        outputs = [output]
        for old, new, expected in cases:
            with self.subTest(expected=expected), self.with_file(path, good.replace(old, new)):
                code, report, output = self.run_preflight(self.layout)
                outputs.append(output)
                self.assertEqual(code, 1)
                details = [c["detail"] for c in report["checks"] if c["check"] == "harness test_env"
                           and c["status"] == "FAIL"]
                self.assertTrue(any(expected in d for d in details), details)
        self.assert_no_secrets("".join(outputs))

    def test_a_training_guild_bridge_left_on_stays_off_live_ports(self):
        """mod-leeroy's compiled defaults put its guild bridge on 127.0.0.1:7878, the live bridge's port. Left on, it
        listens on 127.0.0.1 and the layout's own ports.leeroy, nowhere else."""
        path = self.train_configs / "modules" / "mod_leeroy.conf"
        free, other = free_ports(2)
        own = self.changed(ports__leeroy=free)

        def on(host, port):
            return f"Leeroy.Enable = 1\nLeeroy.Bridge.Host = {host}\nLeeroy.Bridge.Port = {port}\n"

        cases = [
            ("Leeroy.Enable = 1\n", own, "FAIL", "production port"),
            ("Leeroy.Enable = 1\nLeeroy.Bridge.Port = 8085\n", own, "FAIL", "production port"),
            (on("192.0.2.1", free), own, "FAIL", "not 127.0.0.1"),
            (on("localhost", free), own, "FAIL", "not 127.0.0.1"),
            (on("::1", free), own, "FAIL", "not 127.0.0.1"),
            (on("127.0.0.2", free), own, "FAIL", "not 127.0.0.1"),
            (on("127.0.0.1", other), own, "FAIL", f"not the layout's leeroy port {free}"),
            (on("127.0.0.1", free), self.layout, "FAIL", "no leeroy port"),
            ("Leeroy.HumanGuid = 0\n", own, "FAIL", "production port"),   # Enable left to its default, on
            (on("127.0.0.1", free), own, "ok", f"127.0.0.1:{free}"),
            ("Leeroy.Enable = 0\n", self.layout, None, None),
        ]
        for text, layout, status, expected in cases:
            with self.subTest(text=text, leeroy=layout["ports"].get("leeroy")), self.with_file(path, text):
                code, report, output = self.run_preflight(layout)
                found = [c for c in report["checks"] if c["check"] == "config Leeroy.Bridge"]
                if status is None:
                    self.assertEqual(found, [])
                    self.assertEqual(code, 0, output)
                else:
                    self.assertEqual([c["status"] for c in found], [status], output)
                    self.assertIn(expected, found[0]["detail"])
                    self.assertEqual(code, 1 if status == "FAIL" else 0, output)

    def test_rejects_production_ports(self):
        code, report, _ = self.run_preflight(self.changed(ports__world=8085))
        self.assertEqual(code, 1)
        self.assertIn("production port", self.failures(report)["port world"])

    def test_the_mind_voice_and_console_ports_are_production_even_when_unlisted(self):
        for port in (7879, 7880, 7881):   # the test layout's production ports name none of them
            with self.subTest(port=port):
                code, report, output = self.run_preflight(self.changed(ports__leeroy=port))
                self.assertEqual(code, 1, output)
                self.assertIn("production port", self.failures(report)["port leeroy"], output)
        code, report, _ = self.run_preflight(self.changed(ports__dojo_host="0.0.0.0"))
        self.assertIn("not a loopback", self.failures(report)["port dojo_host"])

    def test_reads_the_ports_the_training_configs_would_bind(self):
        """The reviewer's probes: a training conf on a live port passed when the layout did not name that port, and
        authserver.conf (where RealmServerPort lives) was never read."""
        world = self.train_configs / "worldserver.conf"
        auth = self.train_configs / "authserver.conf"
        world_text = world.read_text(encoding="utf-8")
        auth_text = auth.read_text(encoding="utf-8")
        layout = copy.deepcopy(self.layout)
        del layout["ports"]["world"]
        cases = [
            (world, world_text.replace(f"WorldServerPort = {self.world}", "WorldServerPort = 8085"), layout,
             "config WorldServerPort", "production port"),
            (auth, auth_text.replace(f"RealmServerPort = {self.auth}", "RealmServerPort = 3724"), self.layout,
             "config RealmServerPort", "production port"),
            (world, world_text.replace(f"WorldServerPort = {self.world}\n", ""), self.layout,
             "config WorldServerPort", "the default 8085"),
            (auth, auth_text.replace(f"RealmServerPort = {self.auth}\n", ""), self.layout,
             "config RealmServerPort", "the default 3724"),
            (world, world_text.replace("SOAP.Port = 0\n", "") + "SOAP.Enabled = 1\n", self.layout, "config SOAP.Port",
             "the default 7878"),
            (auth, auth_text.replace(f"RealmServerPort = {self.auth}", f"RealmServerPort = {self.world}"), self.layout,
             "config RealmServerPort", "also WorldServerPort"),
        ]
        for path, text, lay, check, words in cases:
            with self.subTest(check=check, words=words):
                with self.with_file(path, text):
                    code, report, _ = self.run_preflight(lay)
                self.assertEqual(code, 1)
                self.assertIn(words, self.failures(report).get(check, ""))
        busy = socket.socket()
        busy.bind(("127.0.0.1", 0))
        busy.listen(1)
        try:
            port = busy.getsockname()[1]
            layout = copy.deepcopy(self.layout)
            del layout["ports"]["auth"]
            with self.with_file(auth, auth_text.replace(f"RealmServerPort = {self.auth}", f"RealmServerPort = {port}")):
                code, report, _ = self.run_preflight(layout)
        finally:
            busy.close()
        self.assertIn("already in use", self.failures(report)["config RealmServerPort"])

    def test_rejects_a_missing_provenance_manifest(self):
        layout = self.changed(provenance=(self.data / "nowhere" / "provenance.json").as_posix())
        code, report, _ = self.run_preflight(layout)
        self.assertEqual(code, 1)
        self.assertIn("missing provenance manifest", self.failures(report)["provenance"])

    def test_write_provenance_never_writes_outside_the_data_root(self):
        """The reviewer's probe: -WriteProvenance used to overwrite <production configs>/worldserver.conf."""
        victim = self.live_configs / "worldserver.conf"
        before = victim.read_bytes()
        stray = self.data / "notes.txt"
        write(stray, "the owner's notes\n")
        try:
            for target, words in ((victim, "not inside the data root"), (self.live / "mind-data" / "p.json", "not inside"),
                                  (stray, "is not a provenance manifest"), (self.data, "not inside the data root"),
                                  (self.data / "manifests", "is a directory")):
                with self.subTest(target=target.name):
                    code, report, output = self.run_preflight(self.changed(provenance=target.as_posix()),
                                                              "-WriteProvenance")
                    self.assertEqual(code, 1, output)
                    self.assertIn(words, self.failures(report)["provenance path"])
                    self.assertIn("not written", self.failures(report)["provenance"])
            self.assertEqual(victim.read_bytes(), before)
            self.assertEqual(stray.read_text(encoding="utf-8"), "the owner's notes\n")
            self.assertFalse((self.live / "mind-data" / "p.json").exists())
        finally:
            stray.unlink()

    def test_write_provenance_waits_for_every_root_check(self):
        target = self.data / "manifests" / "refused.json"
        for layout in (self.changed(roots__build=self.layout["production"]["build"], provenance=target.as_posix()),
                       self.changed(roots__data=self.tmp.as_posix(),
                                    provenance=(self.tmp / "manifests" / "refused.json").as_posix()),
                       self.changed(production__core=(self.live / "typo").as_posix(), provenance=target.as_posix())):
            code, report, output = self.run_preflight(layout, "-WriteProvenance")
            self.assertEqual(code, 1, output)
            self.assertIn("not written", self.failures(report)["provenance"])
        self.assertFalse(target.exists())
        self.assertFalse((self.tmp / "manifests").exists(), "no directory was created either")

    def test_provenance_records_baselines_and_dirty_fingerprints(self):
        dirty = self.live_pb / "src" / "Bot" / "PlayerbotAI.cpp"
        original = dirty.read_bytes()
        target = (self.data / "manifests" / "dirty.json").as_posix()
        try:
            dirty.write_bytes(b"// locally changed\n")
            code, _, output = self.run_preflight(self.changed(provenance=target), "-WriteProvenance")
        finally:
            dirty.write_bytes(original)
        self.assertEqual(code, 0, output)
        manifest = json.loads(Path(target).read_text(encoding="utf-8"))
        self.assertEqual(manifest["kind"], "leeroy-dojo-provenance")
        self.assertEqual(manifest["baseline"]["core"]["head"], git(self.live_core, "rev-parse", "HEAD"))
        self.assertEqual(manifest["isolated"]["core"]["head"], git(self.core, "rev-parse", "HEAD"))
        pb = manifest["baseline"]["playerbots"]
        self.assertEqual(pb["dirty_count"], 1)
        expected = "sha256:" + hashlib.sha256(b"// locally changed\n").hexdigest()
        self.assertEqual(pb["dirty"][0], {"status": " M", "path": "src/Bot/PlayerbotAI.cpp", "fingerprint": expected})
        self.assert_no_secrets(Path(target).read_text(encoding="utf-8"))
        code, _, output = self.run_preflight(self.changed(provenance=target), "-WriteProvenance")
        self.assertEqual(code, 0, "an existing manifest may be replaced")

    def test_rejects_a_core_that_does_not_descend_from_the_baseline(self):
        target = (self.data / "manifests" / "later.json").as_posix()
        layout = self.changed(provenance=target)
        write(self.live_core / "src" / "server" / "later.txt", "a commit the dojo core never saw\n")
        git(self.live_core, "add", "-A")
        git(self.live_core, "commit", "-q", "-m", "later")
        try:
            self.assertEqual(self.run_preflight(layout, "-WriteProvenance")[0], 0)
            code, report, _ = self.run_preflight(layout)
        finally:
            git(self.live_core, "reset", "-q", "--hard", "HEAD~1")
        self.assertEqual(code, 1)
        self.assertIn("baseline", self.failures(report)["baseline core"])

    def test_a_core_move_candidate_descends_from_its_named_upstream_base(self):
        target = (self.data / "manifests" / "move.json").as_posix()
        base = git(self.core, "rev-parse", "HEAD")
        moved = self.changed(provenance=target, bases={"core": base})
        write(self.live_core / "src" / "server" / "local.txt", "a live commit the candidate is not built on\n")
        git(self.live_core, "add", "-A")
        git(self.live_core, "commit", "-q", "-m", "live local")
        try:
            code, report, output = self.run_preflight(moved, "-WriteProvenance")
            self.assertEqual(code, 0, output)
            manifest = json.loads(Path(target).read_text(encoding="utf-8"))
            self.assertEqual(manifest["candidate_bases"]["core"]["head"], base)
            self.assertEqual(manifest["candidate_bases"]["core"]["live_head"], git(self.live_core, "rev-parse", "HEAD"))
            self.assertEqual(manifest["baseline"]["core"]["head"], git(self.live_core, "rev-parse", "HEAD"))
            code, report, output = self.run_preflight(moved)
            self.assertNotIn("baseline core", self.failures(report), output)
            checks = {c["check"]: c["detail"] for c in report["checks"]}
            self.assertIn("layout base", checks["baseline core"])
            # The layout must keep naming the base the manifest recorded.
            code, report, _ = self.run_preflight(self.changed(provenance=target))
            self.assertEqual(code, 1)
            self.assertIn("disagree", self.failures(report)["baseline core"])
        finally:
            git(self.live_core, "reset", "-q", "--hard", "HEAD~1")

    def test_a_named_base_must_be_a_full_ancestor_commit(self):
        target = (self.data / "manifests" / "bad-base.json").as_posix()
        code, report, _ = self.run_preflight(self.changed(provenance=target, bases={"core": "abc123"}), "-WriteProvenance")
        self.assertEqual(code, 1)
        self.assertIn("not a full commit id", self.failures(report)["base core"])
        code, report, _ = self.run_preflight(self.changed(provenance=target, bases={"source": "a" * 40}), "-WriteProvenance")
        self.assertEqual(code, 1)
        self.assertIn("only core and playerbots", self.failures(report)["bases"])
        code, report, _ = self.run_preflight(self.changed(provenance=target, bases={"core": "b" * 40}), "-WriteProvenance")
        self.assertEqual(code, 1)
        self.assertIn("does not descend", self.failures(report)["base core"])
        self.assertIn("not written", self.failures(report)["provenance"])
        self.assertFalse(Path(target).exists())

    def test_changes_nothing_outside_the_data_root(self):
        roots = (self.live, self.core, self.pb, self.source, self.tmp / "rt")
        before = snapshot(*roots)
        target = (self.data / "manifests" / "quiet.json").as_posix()
        self.assertEqual(self.run_preflight(self.changed(provenance=target), "-WriteProvenance")[0], 0)
        self.run_preflight(self.changed(provenance=target))
        self.run_preflight(self.changed(database__schemas__world="acore_world"), "-WriteProvenance")
        self.assertEqual(snapshot(*roots), before)

    def test_never_starts_or_connects_to_anything(self):
        """The only programs on PATH are logging shims; every database and game endpoint is a listener that must
        see no connection. git may only read; cmake and Python may only report a version."""
        shims = self.tmp / "shims"
        shims.mkdir(exist_ok=True)
        log = self.tmp / "shims.log"
        log.unlink(missing_ok=True)
        fake = {"cmake": "cmake version 0.0-shim", "py": "Python 3.12.0", "python3.12": "Python 3.12.0",
                "uv": "/shim/python3.12"}
        if os.name == "nt":
            for name, line in fake.items():
                (shims / f"{name}.cmd").write_text(
                    f'@echo off\r\n>>"{log}" echo {name} %*\r\necho {line}\r\nexit /b 0\r\n', encoding="utf-8")
            (shims / "git.cmd").write_text(
                f'@echo off\r\n>>"{log}" echo git %*\r\n"{GIT}" %*\r\nexit /b %errorlevel%\r\n', encoding="utf-8")
        else:
            for name, line in fake.items():
                path = shims / name
                path.write_text(f"#!/bin/sh\nprintf '%s\\n' \"{name} $*\" >> '{log}'\necho '{line}'\n", encoding="utf-8")
                path.chmod(path.stat().st_mode | stat.S_IEXEC)
            path = shims / "git"
            path.write_text(f"#!/bin/sh\nprintf '%s\\n' \"git $*\" >> '{log}'\nexec '{GIT}' \"$@\"\n", encoding="utf-8")
            path.chmod(path.stat().st_mode | stat.S_IEXEC)
        env = {k: v for k, v in os.environ.items() if k.upper() != "PATH"}
        env["PATH"] = str(shims)
        if os.name == "nt":
            env["ProgramFiles(x86)"] = str(self.tmp / "no-program-files")

        listeners = []
        try:
            for _ in range(3):
                s = socket.socket()
                s.bind(("127.0.0.1", 0))
                s.listen(8)
                s.setblocking(False)
                listeners.append(s)
            db_port, world, auth = (s.getsockname()[1] for s in listeners)
            layout = self.changed(database__port=db_port, ports__world=world, ports__auth=auth)
            layout["production"]["databases"] = [{"host": "127.0.0.1", "port": db_port, "schema": "acore_world"}]
            files = {p: p.read_text(encoding="utf-8") for p in (
                self.train_configs / "worldserver.conf", self.train_configs / "authserver.conf",
                self.train_configs / "modules" / "playerbots.conf", self.live_configs / "worldserver.conf",
                self.live_configs / "authserver.conf", self.live_configs / "modules" / "playerbots.conf")}
            try:
                for path, text in files.items():
                    path.write_text(text.replace(";3306;", f";{db_port};").replace(
                        f"WorldServerPort = {self.world}", f"WorldServerPort = {world}").replace(
                        f"RealmServerPort = {self.auth}", f"RealmServerPort = {auth}"), encoding="utf-8")
                results = [self.run_preflight(layout, env=env),
                           self.run_preflight(self.changed(provenance=(self.data / "m" / "shim.json").as_posix()),
                                              "-WriteProvenance", env=env)]
            finally:
                for path, text in files.items():
                    path.write_text(text, encoding="utf-8")
            for listener in listeners:
                with self.assertRaises(BlockingIOError, msg="the preflight connected to a listener"):
                    listener.accept()[0].close()
        finally:
            for s in listeners:
                s.close()

        for code, report, output in results:
            self.assertIsNotNone(report, output)
            self.assertNotIn("is not recognized", output)
            self.assertNotIn("CommandNotFound", output)
        self.assertEqual(results[1][0], 0, results[1][2])
        calls = log.read_text(encoding="utf-8").splitlines()
        self.assertTrue(calls)
        allowed_git = {"rev-parse", "remote", "status", "merge-base"}
        for call in calls:
            words = call.split()
            tool, args = words[0], words[1:]
            if tool == "git":
                if args == ["--version"]:
                    continue
                self.assertEqual(args[:2], ["-c", "core.fsmonitor=false"], call)
                self.assertEqual(args[2], "-C", call)
                self.assertIn(args[4], allowed_git, call)
                if args[4] == "remote":
                    self.assertIn(args[5:6], ([], ["get-url"]), call)
            else:
                self.assertIn(tool, fake, call)
                self.assertIn(args, (["--version"], ["-3.12", "--version"], ["python", "find", "3.12"]), call)


class PreflightSourceTest(unittest.TestCase):
    def test_names_no_server_or_database_client(self):
        text = SCRIPT.read_text(encoding="utf-8").lower()
        for forbidden in ("start-process", "invoke-expression", "mysql.exe", "& mysql", "worldserver.exe",
                          "authserver.exe", "ac-server.sh", "ac-build.sh", "new-object system.net.sockets",
                          "system.net.sockets", "dns]::gethostentry", "dns]::resolve", "invoke-webrequest",
                          "invoke-restmethod"):
            self.assertNotIn(forbidden, text)

    def test_configure_and_build_run_only_the_build_tools(self):
        """D03: neither uses the production ac-build.sh or ac-server.sh, a database client or a server. The only
        programs they run are the preflight, cmake, git, vswhere and dumpbin."""
        for name in ("configure.ps1", "build.ps1"):
            text = (SCRIPT.parent / name).read_text(encoding="utf-8")
            calls = set(re.findall(r"(?m)(?:^|[\s(=])&\s+(\$?[\w.-]+)", text))
            self.assertTrue(calls, name)
            self.assertLessEqual(calls, {"pwsh", "cmake", "git", "$vswhere", "$dumpbin"}, name)
            self.assertLessEqual(set(re.findall(r"Start-Process\s+-FilePath\s+'([^']+)'", text)), {"cmake"}, name)
            lowered = text.lower()
            for forbidden in ("invoke-expression", "mysql.exe", "ac-server", "system.net.sockets", "bash"):
                self.assertNotIn(forbidden, lowered, name)

    def test_no_script_holds_a_file_open(self):
        """File.ReadLines is lazy: a return or break inside its foreach left CMakeCache.txt open in configure.ps1's
        process, and the reconfigure's cache save then failed silently (AC_ENABLE_DOJO stayed OFF)."""
        for name in ("preflight.ps1", "configure.ps1", "build.ps1"):
            self.assertNotIn("ReadLines(", (SCRIPT.parent / name).read_text(encoding="utf-8"), name)


if __name__ == "__main__":
    unittest.main()
