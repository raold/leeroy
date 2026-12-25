"""modules/mod-dojo as the core build sees it: names, defaults, what the runtime may reach and the shared vendored
json.hpp. Static checks of the source tree; nothing is built or run."""

import hashlib
import re
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
MODULE = REPO / "modules" / "mod-dojo"
LEEROY = REPO / "modules" / "mod-leeroy"
PREFLIGHT = REPO / "scripts" / "dojo" / "preflight.ps1"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def sources(*parts: str) -> list[Path]:
    root = MODULE.joinpath(*parts)
    return sorted(p for p in root.rglob("*") if p.suffix in (".cpp", ".h"))


def includes(path: Path) -> list[tuple[str, str]]:
    return re.findall(r'(?m)^\s*#\s*include\s*([<"])([^>"]+)[>"]', path.read_text(encoding="utf-8"))


class VendoredJsonTest(unittest.TestCase):
    def test_matches_mod_leeroy_byte_for_byte(self):
        """Both modules put deps/ on the core's one `modules` target and the first include directory wins, so the two
        copies of nlohmann/json.hpp must never diverge (mod-dojo.cmake also refuses to configure if they do)."""
        ours = MODULE / "deps" / "nlohmann" / "json.hpp"
        theirs = LEEROY / "deps" / "nlohmann" / "json.hpp"
        self.assertEqual(sha256(ours), sha256(theirs))
        cmake = (MODULE / "mod-dojo.cmake").read_text(encoding="utf-8")
        self.assertIn("modules/mod-leeroy/deps/nlohmann/json.hpp", cmake)
        self.assertIn("differs from mod-leeroy's copy", cmake)


class RegistrationTest(unittest.TestCase):
    def test_cmake_and_loader_follow_the_folder_name(self):
        """CLAUDE.md build trap 1: modules/<dir>/<dir>.cmake and Add<dir, dashes as underscores>Scripts()."""
        self.assertEqual(MODULE.name, "mod-dojo")
        self.assertTrue((MODULE / "mod-dojo.cmake").is_file())
        self.assertEqual(sorted(p.name for p in MODULE.glob("*.cmake")), ["mod-dojo.cmake"])
        self.assertTrue((MODULE / "CMakeLists.txt").is_file())
        defined = {name for path in sources("src")
                   for name in re.findall(r"(?m)^void\s+(Add\w+Scripts)\s*\(\s*\)\s*$\s*\{", path.read_text(encoding="utf-8"))}
        self.assertEqual(defined, {"Addmod_dojoScripts"})

    def test_the_loader_registers_the_world_script(self):
        loader = (MODULE / "src" / "mod_dojo_loader.cpp").read_text(encoding="utf-8")
        self.assertIn("AddSC_dojo_world();\n}", loader)
        runtime = (MODULE / "src" / "Runtime" / "DojoWorldScript.cpp").read_text(encoding="utf-8")
        self.assertRegex(runtime, r"(?m)^void AddSC_dojo_world\(\)\s*\{\s*new DojoWorldScript\(\);\s*"
                                  r"AddSC_dojo_commands\(\);\s*AddSC_dojo_raid\(\);\s*\}")
        commands = (MODULE / "src" / "Runtime" / "DojoCommands.cpp").read_text(encoding="utf-8")
        disabled = commands.split("#else", 1)[1]
        self.assertRegex(disabled, r"void AddSC_dojo_commands\(\)\s*\{\s*\}")   # the disabled variant registers nothing

    def test_tests_stay_out_of_the_core(self):
        """The core collects every source under <module>/src; the test runner and its main() live in tests/."""
        self.assertFalse(any(p.name == "TestMain.cpp" for p in sources("src")))
        for name in ("CMakeLists.txt", "mod-dojo.cmake"):
            text = (MODULE / name).read_text(encoding="utf-8")
            code = "\n".join(line.split("#", 1)[0] for line in text.splitlines())
            self.assertNotIn("add_subdirectory", code, name)
            self.assertNotIn("tests", code, name)


class DefaultsTest(unittest.TestCase):
    def conf(self) -> dict[str, str]:
        text = (MODULE / "conf" / "mod_dojo.conf.dist").read_text(encoding="utf-8")
        return dict(re.findall(r'(?m)^\s*([A-Za-z0-9_.]+)\s*=\s*(.*?)\s*$', text))

    def test_ships_off(self):
        self.assertEqual(self.conf()["Dojo.Enable"], "0")

    def test_the_conf_names_exactly_the_keys_the_runtime_reads(self):
        runtime = (MODULE / "src" / "Runtime" / "DojoWorldScript.cpp").read_text(encoding="utf-8")
        read = set(re.findall(r'GetOption<[^>]+>\("([^"]+)"', runtime))
        self.assertEqual(read, set(self.conf()))
        self.assertIn('GetOption<bool>("Dojo.Enable", false)', runtime)

    def test_the_training_switch_defaults_off(self):
        cmake = (MODULE / "mod-dojo.cmake").read_text(encoding="utf-8")
        self.assertRegex(cmake, r'option\(AC_ENABLE_DOJO "[^"]+" OFF\)')
        self.assertIn("DOJO_TRAINING_BUILD=${DOJO_TRAINING_BUILD}", cmake)
        runtime = (MODULE / "src" / "Runtime" / "DojoWorldScript.cpp").read_text(encoding="utf-8")
        self.assertIn("#ifndef DOJO_TRAINING_BUILD\n#error", runtime)

    def test_marker_and_instance_rules_match_the_preflight(self):
        settings = (MODULE / "src" / "Lib" / "DojoSettings.h").read_text(encoding="utf-8")
        marker = re.search(r'kTrainingMarker = "([^"]+)"', settings).group(1)
        preflight = PREFLIGHT.read_text(encoding="utf-8")
        self.assertEqual(marker, re.search(r"\$DojoMarker = '([^']+)'", preflight).group(1))
        self.assertIn("$DojoIdPattern = '^[A-Za-z0-9._:-]{1,64}$'", preflight)
        self.assertIn("kMaxInstanceBytes = 64", settings)


class BoundaryTest(unittest.TestCase):
    def test_the_library_includes_nothing_from_the_core(self):
        """src/Lib builds without AzerothCore (tests/CMakeLists.txt); it may include itself, the standard library,
        the vendored json and header-only Boost.Asio."""
        lib = {p.name for p in sources("src", "Lib")}
        for path in sources("src", "Lib"):
            for kind, name in includes(path):
                with self.subTest(file=path.name, include=name):
                    if kind == '"':
                        self.assertIn(name, lib)
                    else:
                        self.assertTrue("/" not in name or name.startswith(("nlohmann/", "boost/asio")), name)

    def test_only_the_endpoint_listens_and_nothing_starts_a_thread(self):
        """The endpoint is the one place in the runtime that uses the transport and the lifecycle (whose io thread
        lives in src/Lib); nothing in the runtime touches sockets or starts a thread of its own."""
        endpoint = ("DojoEndpoint.cpp", "DojoEndpoint.h")
        for path in sources("src", "Runtime"):
            text = path.read_text(encoding="utf-8")
            for forbidden in ("asio", "std::thread", "std::async", "tcp::", "Socket"):
                self.assertNotIn(forbidden, text, path.name)
            if path.name not in endpoint:
                text = text.replace("GetTransport()", "")  # the core's: the ship or lift a unit rides
                for forbidden in ("Transport", "Lifecycle"):
                    self.assertNotIn(forbidden, text, path.name)
        cpp = (MODULE / "src" / "Runtime" / "DojoEndpoint.cpp").read_text(encoding="utf-8")
        self.assertIn('constexpr char const* kHost = "127.0.0.1";', cpp)
        self.assertEqual(re.findall(r"_transport->Start\(([^)]*)\)", cpp), ["kHost, 0"])
        self.assertEqual(cpp.count("std::make_unique<Transport>("), 1)

    def test_the_disabled_variant_touches_no_bot_player_or_arena(self):
        """Every reference to playerbots, players, battlegrounds and commands sits inside #if DOJO_TRAINING_BUILD,
        so the variant every ordinary core gets compiles none of it. (Headers only declare.)"""
        for path in [p for p in sources("src", "Runtime") if p.suffix == ".cpp"]:
            outside = disabled_text(path.read_text(encoding="utf-8"))
            for forbidden in ("Playerbot", "Player*", "Player const*", "Battleground", "ChatCommand", "AddPlayerBot",
                              "TeleportTo", "CharacterCreateInfo"):
                self.assertNotIn(forbidden, outside, path.name)

    def test_only_the_director_logs_bots_in_and_only_the_manifests_fixtures(self):
        fixtures = (MODULE / "src" / "Runtime" / "DojoFixtures.cpp").read_text(encoding="utf-8")
        for path in sources("src", "Runtime"):
            if path.name not in ("DojoFixtures.cpp", "DojoRaid.cpp"):
                text = path.read_text(encoding="utf-8")
                self.assertNotIn("AddPlayerBot", text, path.name)
                self.assertNotIn("LogoutPlayerBot", text, path.name)
        self.assertEqual(re.findall(r"AddPlayerBot\(([^;]+)\);", fixtures), ["ObjectGuid(_actors[i].guid), 0"])
        self.assertIn("is not on the fixture account; refusing to touch another account's character", fixtures)

    def test_the_arena_factory_is_unrated_and_never_queued(self):
        fixtures = (MODULE / "src" / "Runtime" / "DojoFixtures.cpp").read_text(encoding="utf-8")
        self.assertIn("CreateNewBattleground(type, bracket, uint8(m.arena.arenaType), false)", fixtures)
        self.assertIn("sBattlegroundMgr->AddBattleground(bg);", fixtures)
        for forbidden in ("StartBattleground", "AddToBGFreeSlotQueue", "SetRated(true)", "sArenaTeamMgr", "SetArenaTeamIdForTeam"):
            self.assertNotIn(forbidden, fixtures)
        commands = (MODULE / "src" / "Runtime" / "DojoCommands.cpp").read_text(encoding="utf-8")
        self.assertIn("return !Dojo::Director::Instance().SuppressesWinCheck(bg);", commands)
        self.assertIn("return bg && _arenaInstance && bg->GetInstanceID() == _arenaInstance;", fixtures)

    def test_commands_are_console_only(self):
        commands = (MODULE / "src" / "Runtime" / "DojoCommands.cpp").read_text(encoding="utf-8")
        entries = re.findall(r'\{"(\w+)", (Handle\w+), (\w+), Console::(\w+)\}', commands)
        self.assertEqual(len(entries), 35)
        for name, _, security, console in entries:
            self.assertEqual((security, console), ("SEC_CONSOLE", "Yes"), name)


def function_body(text: str, signature: str) -> str:
    """The braces-balanced body of the first definition that starts with signature."""
    start = text.index(signature)
    open_at = text.index("{", start)
    depth = 0
    for i in range(open_at, len(text)):
        depth += {"{": 1, "}": -1}.get(text[i], 0)
        if depth == 0:
            return text[open_at:i + 1]
    raise AssertionError(f"unbalanced {signature}")


class ControlTest(unittest.TestCase):
    """Plan Task 6: the external controller and its executor, checked statically."""

    def setUp(self):
        self.executor = (MODULE / "src" / "Runtime" / "DojoExecutor.cpp").read_text(encoding="utf-8")

    def test_only_the_controller_or_scripted_raid_leader_is_owned(self):
        for path in sources("src"):
            text = path.read_text(encoding="utf-8")
            if path.suffix == ".cpp" and path.name != "DojoExecutor.cpp":
                forbidden = ("AcquireExternalControl", "ReleaseExternalControl", "ClearStrategies", "SetNextCheckDelay")
                if path.name == "DojoRaid.cpp":
                    # Only the scripted stimulus is owned; the measured actor must retain stock AI.
                    self.assertEqual(text.count("AcquireExternalControl"), 1)
                    self.assertEqual(text.count("ReleaseExternalControl"), 1)
                    self.assertIn('GET_PLAYERBOT_AI(owner)->AcquireExternalControl("dojo-raid-leader")', text)
                    self.assertIn('if (i == 1 && ownerEpoch) GET_PLAYERBOT_AI(p)->ReleaseExternalControl(ownerEpoch)', text)
                    self.assertIn('#if defined(DOJO_RAID_ACCEPTANCE) && DOJO_RAID_ACCEPTANCE', text)
                    forbidden = ("ClearStrategies", "SetNextCheckDelay")
                for call in forbidden:
                    self.assertNotIn(call, text, path.name)
        self.assertIn('constexpr char const* kOwner = "mod-dojo";', self.executor)
        self.assertIn("ai->AcquireExternalControl(kOwner)", self.executor)
        # Acquisition needs a registered slot, and the director registers only resolved fixture characters.
        fixtures = (MODULE / "src" / "Runtime" / "DojoFixtures.cpp").read_text(encoding="utf-8")
        self.assertEqual(fixtures.count("Control::Instance().Register("), 1)
        resolve = function_body(fixtures, "bool Director::Resolve(")
        self.assertLess(resolve.index("is not on the fixture account"), resolve.index("Control::Instance().Register("))

    def test_the_executor_requests_what_a_client_would(self):
        """D22: costs, cooldowns, range, line of sight, facing and the global cooldown stay the core's, so the executor
        goes through the client opcode handlers and never casts, faces or toggles pets through playerbots helpers."""
        for handler in ("HandleCastSpellOpcode", "HandleCancelCastOpcode", "HandleSetSelectionOpcode",
                        "HandleAttackSwingOpcode", "HandleAttackStopOpcode"):
            self.assertIn(f"GetSession()->{handler}(packet)", self.executor)
        for forbidden in ("->CastSpell(", "CastCustomSpell", "->prepare(", "new Spell(", "botAI->", "ToggleAutocast",
                          "GetCharmInfo", "SetInFront(", "ServerFacade"):
            self.assertNotIn(forbidden, self.executor)

    def test_the_state_read_only_reads(self):
        """Observations and mask queries must not change target, resources, procs or cooldowns: the per-tick read of
        an actor's state calls nothing that writes, and the modifier lookups pass no spell (so no charge is registered
        or dropped)."""
        observer = (MODULE / "src" / "Runtime" / "DojoObservation.cpp").read_text(encoding="utf-8")
        body = function_body(observer, "ActorTruth Observer::Read(")
        allowed = body
        for word in ("CalcPowerCost", "castQueued", "castRemainingMs", "GetCastTimeRemaining", "castKit", "castTotalMs",
                     "GetCastTime", "casting", "IsInCombat", "PendingFor"):
            allowed = allowed.replace(word, "")
        for forbidden in ("Set", "Remove", "Add", "Modify", "Interrupt", "Cast", "Handle", "Stop", "Attack(", "Clear",
                          "Launch", "Teleport", "Record(", "_queue", "_slots", "const_cast", "Push(", "Note("):
            self.assertNotIn(forbidden, allowed, forbidden)
        self.assertIn("self->m_spellModTakingSpell == nullptr", body)
        self.assertIn("CalcPowerCost(self, info->GetSchoolMask(), nullptr)", body)
        self.assertIn("GetMaxRange(false, self, nullptr)", body)

    def test_masks_come_from_the_delayed_observation(self):
        """Task 7 ruling 2: every mask the executor or the episode computes is made from an observation's knowledge,
        never from a read of current state."""
        reset = (MODULE / "src" / "Runtime" / "DojoReset.cpp").read_text(encoding="utf-8")
        endpoint = (MODULE / "src" / "Runtime" / "DojoEndpoint.cpp").read_text(encoding="utf-8")
        for name, text in (("DojoExecutor.cpp", self.executor), ("DojoReset.cpp", reset),
                           ("DojoEndpoint.cpp", endpoint)):
            calls = re.findall(r"ComputeMask\(([^;]+)\);", text)
            self.assertTrue(calls, name)
            for call in calls:
                self.assertRegex(call, r"knowledge", name)
                self.assertIn("Observer::Instance().Rules()", call, name)
        self.assertNotIn("Control::Knowledge", self.executor)

    def test_debug_state_and_observations_leave_on_separate_lines(self):
        """D18: authoritative debug state is stored and printed apart from actor observations."""
        reset = (MODULE / "src" / "Runtime" / "DojoReset.cpp").read_text(encoding="utf-8")
        observe = function_body(reset, "json Episode::ObservationJson(")
        self.assertNotIn("Truth", observe)
        self.assertNotIn("DebugJson", observe)
        self.assertIn('"dojo-debug "', reset)
        self.assertIn('"dojo-observation "', reset)
        lib = (MODULE / "src" / "Lib" / "DojoPerception.cpp").read_text(encoding="utf-8")
        view = function_body(lib, "EnemyView ViewOf(")
        for hidden in ("kit", "gcd", "queued", "pending", "manaRegenBound", "inCombat", "silenced", "fingersOfFrost"):
            self.assertNotIn(hidden, view, hidden)

    def test_only_lifecycle_records_and_anomalies_reach_the_server_log(self):
        """Task 7 ruling 5: trace records stay in the buffer the tooling drains; the log keeps the rest."""
        record = function_body(self.executor, "void Control::Record(")
        self.assertIn("if (Logged(record))", record)
        logged = function_body(self.executor, "bool Logged(")
        for kept in ('"ownership"', '"generation"', '"dropped"', '"refused"', '"stock"'):
            self.assertIn(kept, logged)
        self.assertEqual(self.executor.count('"dojo-trace {}"'), 1)

    def test_a_reset_fences_the_old_generation_first(self):
        """D05: the reset drops the old episode's commands and holds perception before the director touches anything,
        and an action id from before the generation is refused if it ever reaches execution."""
        reset = (MODULE / "src" / "Runtime" / "DojoReset.cpp").read_text(encoding="utf-8")
        body = function_body(reset, "std::string Episode::StartReset(")
        self.assertLess(body.index("Observer::Instance().Hold("), body.index("Director::Instance().StartReset("))
        self.assertLess(body.index("BeginGeneration("), body.index("Director::Instance().StartReset("))
        # The console's reset and the endpoint's both go through it.
        self.assertIn("StartReset(reason, Mode::Console, started)", function_body(reset, "std::string Episode::Reset("))
        self.assertIn("StartReset(reason, Mode::Protocol, started)",
                      function_body(reset, "bool Episode::BeginProtocolReset("))
        execute = function_body(self.executor, "void Control::Execute(")
        self.assertLess(execute.index("command.actionId < _firstActionId"), execute.index("ai->GetExternalControlEpoch()"))

    def test_the_catalog_is_the_manifests_kit(self):
        prepare = function_body(self.executor, "std::string Control::Prepare(")
        self.assertIn("for (KitSpell const& k : manifest.loadout.kit)", prepare)
        self.assertIn("BuildCatalog(kit, error)", prepare)

    def test_movement_is_refused_while_rooted_or_without_control(self):
        move = function_body(self.executor, "Control::Part Control::Move(")
        for state in ('"dead"', '"stunned"', '"rooted"', '"without control"'):
            self.assertIn(state, move)
        self.assertIn("MovePositionToFirstCollision", move)
        self.assertIn("IsBackward(movement) ? MOVE_RUN_BACK : MOVE_RUN", move)


class EndpointTest(unittest.TestCase):
    """Plan Task 8: the worker's protocol endpoint and the episode's outcomes, checked statically."""

    def setUp(self):
        self.endpoint = (MODULE / "src" / "Runtime" / "DojoEndpoint.cpp").read_text(encoding="utf-8")
        self.reset = (MODULE / "src" / "Runtime" / "DojoReset.cpp").read_text(encoding="utf-8")
        self.commands = (MODULE / "src" / "Runtime" / "DojoCommands.cpp").read_text(encoding="utf-8")

    def test_it_runs_on_the_world_tick_after_the_episode(self):
        tick = function_body(self.commands, "void OnUpdate(uint32 diff) override")
        self.assertLess(tick.index("Director::Instance().Update(diff)"), tick.index("Episode::Instance().Update(diff)"))
        self.assertLess(tick.index("Episode::Instance().Update(diff)"), tick.index("Endpoint::Instance().Update()"))

    def test_steps_queue_through_the_controller_with_the_protocol_as_producer(self):
        step = function_body(self.endpoint, "void Endpoint::BeginStep(")
        self.assertIn('Control::Instance().Enqueue(actor, action, "protocol",', step)
        for forbidden in ("HandleCastSpellOpcode", "CastSpell", "Execute(", "->Kill", "SetHealth"):
            self.assertNotIn(forbidden, self.endpoint)

    def test_observations_and_the_debug_stream_stay_apart(self):
        """D18: what an actor gets in a result is its delayed observation and mask; the boundary's authoritative
        state is kept for the separate debug stream only."""
        observe = function_body(self.endpoint, "bool Endpoint::Observations(")
        for hidden in ("Debug", "Truth", "Standings", "GetHealth"):
            self.assertNotIn(hidden, observe)
        self.assertIn("Observer::Instance().Observe(i, now, reason)", observe)
        self.assertIn('"dojo-boundary "', self.endpoint)
        complete = function_body(self.endpoint, "void Endpoint::CompleteStep(")
        self.assertNotIn("DebugJson", complete)

    def test_an_abort_is_a_worker_fault_never_a_lost_game(self):
        progress = function_body(self.endpoint, "void Endpoint::Progress(")
        self.assertIn("Apply(_lifecycle->Fault());", progress)
        complete = function_body(self.endpoint, "void Endpoint::CompleteStep(")
        self.assertIn('{"truncated", false}', complete)
        self.assertIn("Rewards(standings, _potential, outcome)", complete)

    def test_the_dojo_decides_outcomes_and_never_ends_the_arena(self):
        running = self.reset[self.reset.index("case Phase::Running:"):]
        running = running[:running.index("default:")]
        self.assertIn("DecideOutcome(standings,", running)
        for forbidden in ("EndBattleground", "SetWinner", "UpdateArenaWorldState"):
            self.assertNotIn(forbidden, self.reset)
            self.assertNotIn(forbidden, self.endpoint)

    def test_the_stock_baseline_hands_back_and_takes_ownership_again(self):
        stock = function_body(self.reset, "std::string Episode::Stock(")
        self.assertIn("Control::Instance().Release(i)", stock)
        stop = function_body(self.reset, "void Episode::Stop(")
        self.assertIn("Control::Instance().Own(i)", stop)


class PlayerbotsSeriesTest(unittest.TestCase):
    """The dojo's playerbots patch series (scripts/dojo/patches.ps1 verifies the isolated checkout against it)."""

    SERIES = REPO / "patches" / "dojo" / "mod-playerbots"

    def patches(self) -> list[Path]:
        return sorted(self.SERIES.glob("*.patch"))

    # Upstream's integration-test harness, carried with its author for the dojo only (never patches/mod-playerbots).
    UPSTREAM = {"0002-feat-test-integration-test-framework-and-generic-sce.patch": "#2595",
                "0003-feat-test-raid-and-dps-benchmark-scenarios.patch": "#2596"}
    # The external-controller seam (0001), and, deliberately, 0005's Blackrock Caverns plan seam: a training-only
    # observer hook for bots' beam and Karsh plans (0006 adds Rom'ogg's chain and Skullcracker plans, 0007 the
    # Skullcracker's NoPath and Unsearched), inert without an observer, in the dojo series only. Nothing else.
    SEAM = {"src/Bot/PlayerbotAI.cpp", "src/Bot/PlayerbotAI.h",
            "src/Ai/Dungeon/BRC/BRCPlanHook.h", "src/Ai/Dungeon/BRC/BRCTriggers.cpp"}

    def test_the_series_is_ours_and_narrow(self):
        patches = self.patches()
        self.assertTrue(patches)
        self.assertFalse((REPO / "patches" / "mod-playerbots").joinpath("dojo").exists())
        for patch in patches:
            if patch.name in self.UPSTREAM:
                continue
            text = patch.read_text(encoding="utf-8")
            with self.subTest(patch=patch.name):
                self.assertIn("From: raold <868138+raold@users.noreply.github.com>", text)
                self.assertNotIn("Co-Authored-By", text)
                self.assertNotIn("Co-authored-by", text)
                self.assertEqual(self.own_patch_problems(text), [])

    def upstream_harness_files(self) -> set[str]:
        """The src/Test files the upstream harness patches create; each is guarded whole (next test)."""
        files = set()
        for name in self.UPSTREAM:
            text = (self.SERIES / name).read_text(encoding="utf-8")
            files |= set(re.findall(r"(?m)^diff --git a/(src/Test/\S+) b/\S+\nnew file mode", text))
        return files

    def own_patch_problems(self, text: str) -> list[str]:
        """Our patch is either a seam (SEAM), or a fix inside the upstream harness: only files an upstream
        harness patch creates (each guarded whole by PLAYERBOTS_INTEGRATION_TESTS), no file added or deleted, the
        guard lines untouched. Never both, never anything else."""
        touched = set(re.findall(r"(?m)^diff --git a/(\S+) b/", text))
        if not (touched and all(t.startswith("src/Test/") for t in touched)):
            outside = touched - self.SEAM
            return [f"outside the controller seam: {sorted(outside)}"] if outside else []
        problems = []
        if not touched <= self.upstream_harness_files():
            problems.append(f"not an upstream harness file: {sorted(touched - self.upstream_harness_files())}")
        if re.search(r"(?m)^(new|deleted) file mode", text):
            problems.append("adds or deletes a file")
        changed = [line[1:] for line in text.splitlines() if line[:1] in "+-" and not line.startswith(("+++", "---"))]
        if any("PLAYERBOTS_INTEGRATION_TESTS" in c for c in changed):
            problems.append("edits a guard line")
        return problems

    def test_a_harness_fix_cannot_escape_the_guard(self):
        """The series check refuses a local src/Test patch that adds an unguarded file or edits a guard line."""
        known = sorted(self.upstream_harness_files())
        self.assertIn("src/Test/TestReporting.cpp", known)
        cases = {
            "unguarded new file": "diff --git a/src/Test/Unguarded.cpp b/src/Test/Unguarded.cpp\nnew file mode 100644\n"
                                  "+int x;\n",
            "guard line edited": f"diff --git a/{known[0]} b/{known[0]}\n-#ifdef PLAYERBOTS_INTEGRATION_TESTS\n"
                                 "+// gone\n",
            "harness and seam mixed": f"diff --git a/{known[0]} b/{known[0]}\n+int y;\n"
                                      "diff --git a/src/Bot/PlayerbotAI.cpp b/src/Bot/PlayerbotAI.cpp\n+int z;\n",
        }
        for label, text in cases.items():
            with self.subTest(case=label):
                self.assertNotEqual(self.own_patch_problems(text), [])
        self.assertEqual(self.own_patch_problems(f"diff --git a/{known[0]} b/{known[0]}\n+int ok;\n"), [])

    def test_the_brc_plan_seam_is_exactly_its_two_files(self):
        """0005's Blackrock Caverns plan hook is a seam of two named files; nothing else in BRC rides on it."""
        hook = ("diff --git a/src/Ai/Dungeon/BRC/BRCPlanHook.h b/src/Ai/Dungeon/BRC/BRCPlanHook.h\nnew file mode 100644\n"
                "+int x;\ndiff --git a/src/Ai/Dungeon/BRC/BRCTriggers.cpp b/src/Ai/Dungeon/BRC/BRCTriggers.cpp\n+int y;\n")
        self.assertEqual(self.own_patch_problems(hook), [])
        known = sorted(self.upstream_harness_files())
        for label, path in (("the strategy's rules", "src/Ai/Dungeon/BRC/BRCRules.h"),
                            ("the strategy's actions", "src/Ai/Dungeon/BRC/BRCActions.cpp"),
                            ("another dungeon", "src/Ai/Dungeon/Uldaman/UldamanTriggers.cpp"),
                            ("an upstream harness file", known[0])):
            with self.subTest(case=label):
                self.assertNotEqual(self.own_patch_problems(hook + f"diff --git a/{path} b/{path}\n+int z;\n"), [])

    def test_the_upstream_harness_is_inert_unless_built_in(self):
        """#2595/#2596 keep upstream's author and touch only the harness; every compiled file and the one shared
        registration sit behind PLAYERBOTS_INTEGRATION_TESTS, so a dojo build without -IntegrationTests links none."""
        names = {p.name for p in self.patches()}
        self.assertLessEqual(set(self.UPSTREAM), names)
        for name, pr in self.UPSTREAM.items():
            text = (self.SERIES / name).read_text(encoding="utf-8")
            with self.subTest(patch=name):
                self.assertNotIn("From: raold", text)
                self.assertRegex(text, r"(?m)^From: Yuof <6691056\+Yuof@users\.noreply\.github\.com>$")
                self.assertIn(f"Upstream mod-playerbots/mod-playerbots{pr}", text)
                files = re.split(r"(?m)^diff --git a/(\S+) b/\S+\n", text)[1:]
                for path, diff in zip(files[0::2], files[1::2]):
                    added = [line[1:] for line in diff.splitlines() if line.startswith("+") and not line.startswith("+++")]
                    removed = [line for line in diff.splitlines() if line.startswith("-") and not line.startswith("---")]
                    self.assertEqual(removed, [], path)
                    if path.startswith("apps/integration-tests/"):
                        continue
                    if path.startswith("src/Test/"):
                        if not diff.startswith("new file mode"):
                            continue  # an addition inside a file the harness already guards
                        self.assertIn("#ifdef PLAYERBOTS_INTEGRATION_TESTS", added, path)
                        self.assertEqual(added[-1], "#endif  // PLAYERBOTS_INTEGRATION_TESTS", path)
                    elif path == "src/Script/Playerbots.cpp":
                        self.assertEqual([a for a in added if a.strip()], [
                            "#ifdef PLAYERBOTS_INTEGRATION_TESTS", "void AddPlayerbotsIntegrationTestScripts();",
                            "#endif", "#ifdef PLAYERBOTS_INTEGRATION_TESTS",
                            "    AddPlayerbotsIntegrationTestScripts();", "#endif"])
                    elif path == "mod-playerbots.cmake":
                        self.assertIn('option(PLAYERBOTS_INTEGRATION_TESTS "Compile mod-playerbots integration test '
                                      'scenarios" OFF)', added)
                        self.assertIn("if(PLAYERBOTS_INTEGRATION_TESTS)", added)
                    else:
                        self.fail(f"{name} touches {path}, outside the harness")
        # The shared registration keeps ours (patch 0020 of the production series) beside it.
        harness = (self.SERIES / "0002-feat-test-integration-test-framework-and-generic-sce.patch").read_text(
            encoding="utf-8")
        self.assertIn(" AddSC_RaidVehicleTraceScripts();\n+#ifdef PLAYERBOTS_INTEGRATION_TESTS\n", harness)

    def test_the_gate_skips_everything_after_the_fall_information(self):
        text = "".join(p.read_text(encoding="utf-8") for p in self.patches())
        gate = ("+    if (IsExternallyControlled())\n+    {\n+        ++_externalControlSkippedUpdates;\n"
                "+        return;\n+    }\n")
        self.assertIn(gate, text)
        # The hunk that adds it sits in UpdateAI between the fall information and the cheat refill; patches.ps1
        # checks the whole order (cheats, UpdateAIReaction, UpdateAIInternal) in the isolated checkout itself.
        hunk = text[text.rindex("\n@@ -", 0, text.index(gate)) + 1:]
        hunk = hunk[:hunk.index("\n@@ ")]
        self.assertIn("void PlayerbotAI::UpdateAI(uint32 elapsed, bool minimal)", hunk.splitlines()[0])
        self.assertLess(hunk.index("bot->SetFallInformation(0, bot->GetPositionZ());"), hunk.index(gate))
        self.assertLess(hunk.index(gate), hunk.index("// Handle cheat options"))
        for refused in ("void PlayerbotAI::HandleCommand(", "bool PlayerbotAI::DoSpecificAction(",
                        "bool PlayerbotAI::CastSpell(uint32 spellId, Unit* target", "void PlayerbotAI::RequestSpellInterrupt()",
                        "void PlayerbotAI::QueueChatResponse("):
            self.assertIn(refused, text)
        self.assertIn("Reset(true);", text)


def disabled_text(text: str) -> str:
    """The source as the disabled variant compiles it: every #if DOJO_TRAINING_BUILD region (up to its #else or
    #endif) removed, nested conditionals followed."""
    out, stack = [], []   # stack of (is_training_region, in_else)
    for line in text.splitlines():
        s = line.strip()
        if s.startswith("#if"):
            stack.append([s == "#if DOJO_TRAINING_BUILD", False])
            continue
        if s.startswith("#else") and stack:
            stack[-1][1] = True
            continue
        if s.startswith("#endif") and stack:
            stack.pop()
            continue
        if any(training and not in_else for training, in_else in stack):
            continue
        out.append(line)
    return "\n".join(out)


if __name__ == "__main__":
    unittest.main()
