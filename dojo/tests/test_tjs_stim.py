"""`realm tjs-stim`: the Temple of the Jade Serpent gate's in-world stimuli (S1-S7) on a stopped dojo realm with
mod-leeroy off, in two boots: the wipe, a quick kill of each boss, the four Lorewalker wipes, S7's two parts and S2's
restart-prep; then S2's restart, S5's figments and S6's entrance. The gates are judged from their lines
(tjs.stimulus_gates), and the Scroll's slow case alone has 600 s (design D4)."""

import json
import re
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from instance_lines import boot_log
from leeroy_dojo.realm import basis, brc_stim, mysql, sets, stim, tjs, tjs_stim, tott_stim
from leeroy_dojo.realm.layout import LayoutError
from leeroy_dojo.realm.stim import core_pin_refusal
from test_tjs_judge import clean
from test_tott_stim import RECEIVE_LOOP, RUNTIME, WORLD_SESSION, damage_rows, stage_world, write_core
from test_tott_stim import held as stim_held

PREP = 77
LINES = {
    "wipe": clean()["wipe"], "restart-prep": [], "restart": clean()["restart"], "figments": clean()["figments"],
    "entrance": clean()["entrance"],
    **{f"quickkill {b}": [x] for b, x in zip(tjs.BOSSES, clean()["quickkill"])},
    **{f"lorewalker-wipe {c}": [x] for c, x in zip(tjs.CASES, clean()["lorewalker-wipe"])},
    **{f"s7 {p}": [x] for p, x in zip(("a", "b"), clean()["s7"])},
}
FACTS = {"restart-prep": {"instance": PREP}}
ORDER = ([["wipe"]] + [["quickkill", b] for b in tjs.BOSSES] + [["lorewalker-wipe", c] for c in tjs.CASES]
         + [["s7", "a"], ["s7", "b"], ["restart-prep"], ["restart", str(PREP)], ["figments"], ["entrance"]])
SESSIONS = ["before-restart", "restart"]
NATIVE = RUNTIME / "DojoTjsStimulus.cpp"
SLUGS = ("temple-of-the-jade-serpent", "temple-of-the-jade-serpent-creatures")
WISE_MARI = RUNTIME.parents[2] / "mod-leeroy" / "src" / "Dungeons" / "TempleOfTheJadeSerpent" / "WiseMari.cpp"
LOREWALKER = WISE_MARI.parent / "Lorewalker.cpp"
SHA_OF_DOUBT = WISE_MARI.parent / "ShaOfDoubt.cpp"
STIM_H = RUNTIME.parent / "Lib" / "DojoTjsStim.h"
TJS_H = WISE_MARI.parent / "TempleOfTheJadeSerpent.h"
SPELL_SLUG = "jade-serpent-spells"
# The spell layer as spellconv.py writes it: spell_dbc rows with their column lists, the other DBC tables' rows
# positional (#716 review r1 I1). Synthetic ids.
SPELLS = """START TRANSACTION;
INSERT INTO `spellradius_dbc` VALUES (9001, 8, 0, 8);
INSERT INTO `spell_dbc` (`ID`, `SpellName_Lang_enUS`) VALUES (91001, 'Synthetic one');
INSERT INTO `spell_dbc` (`ID`, `SpellName_Lang_enUS`) VALUES (91002, 'Synthetic, two');
INSERT INTO `creaturedisplayinfo_dbc` VALUES (9002, 1, 0);
COMMIT;
"""
UNIT = "src/server/game/Entities/Unit/Unit.cpp"
# Unit::NearTeleportTo in the dojo core (020e207d), which the stimulus's NearTo copies for a player (#716 review r1 M5);
# the pin digests it with its comments gone and its whitespace collapsed, so the lines may wrap here.
NEAR_TELEPORT = """void Unit::NearTeleportTo(float x, float y, float z, float orientation, bool casting /*= false*/,
    bool vehicleTeleport /*= false*/, bool withPet /*= false*/, bool removeTransport /*= false*/,
    bool transportTeleport /*= false*/)
{
    DisableSpline();
    if (IsPlayer())
        ToPlayer()->TeleportTo(GetMapId(), x, y, z, orientation, TELE_TO_NOT_LEAVE_COMBAT |
            (removeTransport ? 0 : TELE_TO_NOT_LEAVE_TRANSPORT) | TELE_TO_NOT_UNSUMMON_PET | (casting ? TELE_TO_SPELL : 0) |
            (vehicleTeleport ? TELE_TO_NOT_LEAVE_VEHICLE : 0) | (withPet ? TELE_TO_WITH_PET : 0) |
            (transportTeleport ? TELE_TO_TRANSPORT_TELEPORT : 0));
    else
    {
        Position pos = {x, y, z, orientation};
        SendTeleportPacket(pos);
        UpdatePosition(x, y, z, orientation, true);
        UpdateObjectVisibility();
        GetMotionMaster()->ReinitializeMovement();
    }
}

"""


def write_tjs_core(root, loop=RECEIVE_LOOP, near=NEAR_TELEPORT):
    """A core tree with the receive loop and Unit::NearTeleportTo, the two spans the TJS stimulus copies."""
    write_core(root, loop)
    path = Path(root) / UNIT
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(near + "void Unit::SendTameFailure(uint8 result)\n{\n}\n", encoding="utf-8")
    return path


def stage_tjs_world(layout, triggers=10):
    """TJS's world content: its two --sql-out files, the creatures one with `triggers` of Wise Mari's Bottom volley
    triggers (56542) on map 960 and one on another map, which is not counted, and the spell layer: the synthetic spells
    and the ones counted as hits."""
    stage_world(layout, SLUGS)
    folder = Path(layout.data) / "sql"
    creatures = folder / f"{SLUGS[1]}.sql"
    rows = [f"INSERT INTO `creature` (`guid`, `id`, `map`) VALUES ({9100 + n}, 56542, 960);" for n in range(triggers)]
    rows.append("INSERT INTO `creature` (`guid`, `id`, `map`) VALUES (9200, 56542, 1);")
    creatures.write_text(creatures.read_text(encoding="utf-8") + "\n".join(rows) + "\n", encoding="utf-8")
    (folder / f"{SPELL_SLUG}.sql").write_text(SPELLS + damage_rows(tjs_stim.DUNGEON.hits), encoding="utf-8")


class FakeNative:
    """`dojo tjs` as the native stimulus answers it: each logs in, then ends done with its lines and facts."""

    def __init__(self, lines=None, fail=(), facts=None):
        self.lines = LINES if lines is None else lines
        self.fail = dict(fail)
        self.facts = FACTS if facts is None else facts
        self.sent = []
        self.entered = []  # (name, argument, instance) of each stimulus since the last boot's logs were kept
        self.trial = None

    def command(self, text):
        self.sent.append(text)
        words = text.split()
        if text.startswith("dojo tjs start "):
            key = words[3] if words[3] == "restart" else " ".join([words[3]] + words[5:])
            arg = words[5] if words[5:] else None
            facts = self.facts.get(key, {"instance": int(arg) if key == "restart" else len(self.entered) + 1})
            self.trial = dict(key=key, name=words[3], token=words[4], polls=0, facts=facts)
            self.entered.append((words[3], arg, facts.get("instance", 0)))
            return "dojo tjs: started"
        if text == "dojo tjs status":
            t = self.trial
            t["polls"] += 1
            out = dict(kind="dojo-tjs", format=1, stimulus=t["name"], token=t["token"], state="login", failure="",
                       notes=[], lines=[], facts={}, elapsed_ms=t["polls"] * 500, cleanup=False)
            if t["polls"] == 1:
                return "dojo-tjs " + json.dumps(out)
            key = t["key"]
            return "dojo-tjs " + json.dumps(out | dict(
                state="done", failure=self.fail.get(key, ""), cleanup=True, facts=t["facts"],
                lines=[] if key in self.fail else self.lines[key]))
        return ""


class RunTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        for name in ("build", "data", "logs", "configs/modules", "source"):
            (root / name).mkdir(parents=True)
        # The trace check fails closed: the realm's configs exist, untraced.
        (root / "configs/worldserver.conf").write_text("", encoding="utf-8")
        (root / "configs/modules/playerbots.conf").write_text("Playerbots.Enabled = 1\n", encoding="utf-8")
        write_tjs_core(root / "core")
        (root / "build/dojo-configure.json").write_text(json.dumps(dict(offline_acceptance=True)), encoding="utf-8")
        self.leeroy = root / "configs/modules/mod_leeroy.conf"
        self.leeroy.write_text("Leeroy.Enable = 0\n", encoding="utf-8")
        self.layout = SimpleNamespace(rules_overlay=None, roots=dict(build=str(root / "build"),
                                      source=str(root / "source"), core=str(root / "core")),
                                      configs=root / "configs", data=root / "data",
                                      logs=root / "logs", server=SimpleNamespace(root_cnf="x"))
        self.running = False
        self.native = FakeNative()
        self.calls = []
        self.live = []
        self.windows = []  # each stimulus's poll budget, in seconds, as the runner asked for it
        real_polls = stim.polls
        patches = dict(
            running=patch.object(tjs_stim.world, "running", side_effect=lambda _: self.running),
            preflight=patch.object(tjs_stim.world, "preflight", return_value={"ok": True}),
            identity=patch.object(tjs_stim.mysql, "verify_identity"),
            client=patch.object(tjs_stim.mysql, "Client"),
            source=patch.object(basis, "read", return_value=(dict(revisions=dict(source="b"), judge="b"), {})),
            merges=patch.object(basis, "merges", return_value=[]),
            rows=patch.object(basis, "rows", return_value={}),
            accounts=patch.object(tjs_stim.offline, "_fixture_accounts"),
            fixture=patch.object(tjs_stim.offline, "prepare_fixture", side_effect=self.prepare),
            logs=patch.object(tjs_stim.offline, "retain_runtime_logs", side_effect=self.keep_logs),
            presence=patch.object(tjs_stim.presence, "owner_offline", side_effect=self.presence),
            start=patch.object(tjs_stim.world, "start", side_effect=self.start),
            stop=patch.object(tjs_stim.world, "stop", side_effect=self.stop),
            ra=patch.object(tjs_stim.world, "ra", side_effect=self.ra),
            sleep=patch.object(tjs_stim.time, "sleep"),
            polls=patch.object(stim, "polls", side_effect=lambda s: (self.windows.append(s), real_polls(s))[1]))
        for p in patches.values():
            p.start()
        self.addCleanup(patch.stopall)
        stage_tjs_world(self.layout)

    def prepare(self, layout, log=print, trace_ok=False):
        self.assertFalse(trace_ok, "a gate's stimuli never pass the trace opt-in to the fixture's boot")
        return dict(guild=3), "d" * 64

    def start(self, layout, log=print, trace_ok=False):
        self.assertFalse(trace_ok, "a gate's stimuli never opt in to world.start's trace refusal")
        self.calls.append(("start",))
        self.running = True

    def stop(self, layout, log=print):
        self.calls.append(("stop", len(self.native.sent)))
        self.running = False

    def presence(self, layout, log=print, label="A/B"):
        self.calls.append(("presence", self.running, label))
        return self.live.pop(0) if self.live else None

    def keep_logs(self, layout, out, started_at):
        self.calls.append(("logs", Path(out).name, self.running))
        entered, self.native.entered = self.native.entered, []
        (Path(out) / "Server.log").write_text("\n".join(self.server_log(entered)) + "\n", encoding="utf-8")
        return {"Server.log": Path(out).name}

    def server_log(self, entered):
        return boot_log("tjs", entered)

    def ra(self, layout):
        native, calls = self.native, self.calls

        class Ctx:
            def __enter__(self_inner):
                calls.append(("ra",))
                return native

            def __exit__(self_inner, *exc):
                return False
        return Ctx()

    def report(self):
        report = tjs_stim.run(self.layout, log=lambda _: None)
        on_disk = json.loads((Path(report["out"]) / "report.json").read_text(encoding="utf-8"))
        self.assertEqual(on_disk["ok"], report["ok"])
        return report

    def starts(self):
        return [t.split()[3:4] + t.split()[5:] for t in self.native.sent if t.startswith("dojo tjs start ")]

    def verdicts(self, report):
        return {g["name"]: g["verdict"] for g in report["gates"]}

    def test_runs_every_stimulus_in_two_boots_and_judges_each_stimulus_gate(self):
        report = self.report()
        self.assertTrue(report["ok"], report)
        self.assertEqual(self.starts(), ORDER)
        self.assertEqual([(g["name"], g["verdict"]) for g in report["gates"]],
                         [(name, "pass") for name in tjs.STIM_GATES])
        self.assertEqual(report["kind"], "dojo-tjs-stim")
        self.assertTrue(report["stopped"])

    def test_the_world_restarts_into_the_prepared_instance(self):
        self.report()
        self.assertEqual([c[0] for c in self.calls], ["presence", "start", "ra", "stop", "logs",
                                                      "presence", "start", "ra", "stop", "logs"])
        stop = next(c[1] for c in self.calls if c[0] == "stop")
        sent = [t.split()[3] for t in self.native.sent[:stop] if t.startswith("dojo tjs start ")]
        self.assertEqual(sent[-1], "restart-prep")
        self.assertEqual([c[1] for c in self.calls if c[0] == "logs"], SESSIONS)

    def test_each_token_is_its_own_and_fits_the_native_rule(self):
        self.report()
        tokens = [t.split()[4] for t in self.native.sent if t.startswith("dojo tjs start ")]
        self.assertEqual(len(set(tokens)), len(tokens))
        for token in tokens:
            self.assertRegex(token, r"^tjs-[a-z0-9-]{1,60}$")

    def test_the_scroll_s_slow_case_alone_has_600_s(self):
        self.report()
        self.assertEqual(len(self.windows), len(ORDER))
        slow = ORDER.index(["lorewalker-wipe", "scroll-decay"])
        self.assertEqual(self.windows[slow], 600)
        self.assertEqual({w for i, w in enumerate(self.windows) if i != slow}, {480})
        self.assertEqual(stim.deadline_s(tjs_stim.DUNGEON, "lorewalker-wipe", "scroll-decay"), 600)
        self.assertEqual(stim.deadline_s(tjs_stim.DUNGEON, "lorewalker-wipe", "suns2"), 480)

    def test_brc_s_and_tott_s_tables_keep_one_deadline(self):
        for d in (brc_stim.DUNGEON, tott_stim.DUNGEON):
            self.assertEqual(d.deadlines, ())
            for session in d.sessions:
                for name, arg in session:
                    self.assertEqual(stim.deadline_s(d, name, arg), d.deadline_s)

    def test_refused_with_mod_leeroy_on_before_any_change(self):
        for text in ("Leeroy.Enable = 1\n", ""):
            with self.subTest(text=text):
                self.leeroy.write_text(text, encoding="utf-8")
                with self.assertRaises(LayoutError):
                    tjs_stim.run(self.layout, log=lambda _: None)
                self.assertEqual(self.calls, [])

    def test_refused_before_any_change_when_the_cores_receive_loop_changed(self):
        changed = RECEIVE_LOOP.replace("opHandle->Call(this, *packet);",
                                       "sScriptMgr->OnPacketReceived(this, *packet);\nopHandle->Call(this, *packet);", 1)
        write_tjs_core(Path(self.layout.roots["core"]), changed)
        with self.assertRaises(LayoutError) as refused:
            tjs_stim.run(self.layout, log=lambda _: None)
        self.assertIn(WORLD_SESSION, str(refused.exception))
        self.assertEqual(self.native.sent, [])

    def test_refused_before_any_change_when_the_cores_near_teleport_changed(self):
        """#716 review r1 M5: NearTo is a player's NearTeleportTo with its answer kept; a core whose NearTeleportTo
        changed refuses the run, so the copy is read again before it can drift."""
        self.assertIsNone(core_pin_refusal(self.layout.roots["core"], tjs_stim.NEAR_TELEPORT))
        changed = NEAR_TELEPORT.replace("TELE_TO_NOT_UNSUMMON_PET |", "TELE_TO_NOT_UNSUMMON_PET | TELE_TO_SPELL |", 1)
        write_tjs_core(Path(self.layout.roots["core"]), near=changed)
        with self.assertRaises(LayoutError) as refused:
            tjs_stim.run(self.layout, log=lambda _: None)
        self.assertIn(UNIT, str(refused.exception))
        self.assertIn("NearTo", str(refused.exception))
        self.assertEqual(self.native.sent, [])
        self.assertNotIn(("start",), self.calls)

    def test_each_dungeon_names_the_world_content_its_stimuli_need(self):
        """The install_cata.py --sql-out files the dojo world loads for each dungeon, the sets' own for BRC and ToT."""
        self.assertEqual(tjs_stim.DUNGEON.slugs, SLUGS)
        self.assertEqual(brc_stim.DUNGEON.slugs, sets.BRC.slugs)
        self.assertEqual(tott_stim.DUNGEON.slugs, sets.TOTT.slugs)
        # TJS's spells are their own layer (#716 review r1 I1); BRC's and ToT's ride in their creatures files.
        self.assertEqual(tjs_stim.DUNGEON.spell_slugs, (SPELL_SLUG,))
        self.assertEqual((brc_stim.DUNGEON.spell_slugs, tott_stim.DUNGEON.spell_slugs), ((), ()))
        # Mari's stand counts on every trigger her Bottom volley fires (#716 review r1 M4); nothing else is counted.
        (count,) = tjs_stim.DUNGEON.counts
        self.assertEqual((count.slug, count.table, dict(count.where), count.count),
                         (SLUGS[1], "creature", {"id": 56542, "map": 960}, tjs_stim.HYDROLANCE_TRIGGERS))
        self.assertEqual((brc_stim.DUNGEON.counts, tott_stim.DUNGEON.counts), ((), ()))

    def test_the_trigger_count_is_the_runtime_s_and_its_ids_the_script_s(self):
        """The prepare step checks the overlay's 56542 rows against the count the runtime's stand fails short of."""
        self.assertEqual(re.findall(r"constexpr uint32 StandTriggers = (\d+);", NATIVE.read_text(encoding="utf-8")),
                         [str(tjs_stim.HYDROLANCE_TRIGGERS)])
        header = TJS_H.read_text(encoding="utf-8")
        (count,) = tjs_stim.DUNGEON.counts
        self.assertEqual(re.findall(r"NPC_HYDROLANCE_TRIGGER = (\d+),", header), [str(dict(count.where)["id"])])
        self.assertEqual(re.findall(r"inline constexpr uint32 MapId = (\d+);", header), [str(dict(count.where)["map"])])

    def test_refused_at_prepare_when_the_world_content_is_not_loaded(self):
        """A dojo world without the dungeon's rows is refused before the fixture, a boot or any stimulus, never failed
        inside a boot."""
        folder = Path(self.layout.data) / "sql"

        def no_file():
            (folder / f"{SLUGS[1]}.sql").unlink()

        def no_rows():
            mysql.Client.return_value.query.side_effect = lambda *a, **k: [["0"]]

        def not_sql_out():
            (folder / f"{SLUGS[0]}.sql").write_text("INSERT INTO `creature` VALUES (1);\n", encoding="utf-8")

        def no_spell_file():
            (folder / f"{SPELL_SLUG}.sql").unlink()

        def no_spells():  # every row but the spell layer's
            mysql.Client.return_value.query.side_effect = (
                lambda sql, *a, **k: [["0"]] if "`spell_dbc`" in sql else stim_held(sql))

        def bad_spell_row():
            (folder / f"{SPELL_SLUG}.sql").write_text(
                SPELLS.replace("COMMIT;", "INSERT INTO `spell_dbc` (`ID`, `SpellName_Lang_enUS`) VALUES (91003);\nCOMMIT;"),
                encoding="utf-8")

        def harmless_hit():  # Wash Away as a spell that only triggers another
            path = folder / f"{SPELL_SLUG}.sql"
            path.write_text(path.read_text(encoding="utf-8").replace("(106334, 2)", "(106334, 32)"), encoding="utf-8")

        def no_spell_rows():
            (folder / f"{SPELL_SLUG}.sql").write_text("INSERT INTO `spellradius_dbc` VALUES (9001, 8, 0, 8);\n",
                                                      encoding="utf-8")

        def short_triggers():
            stage_tjs_world(self.layout, triggers=9)

        def long_triggers():
            stage_tjs_world(self.layout, triggers=11)

        for case, words in ((no_file, (SLUGS[1], "--sql-out")), (no_rows, ("guids 13", "sql-load")),
                            (not_sql_out, (f"{SLUGS[0]}.sql", "line 1")),
                            (no_spell_file, (SPELL_SLUG, "spell layer")),
                            (no_spells, ("spell layer", SPELL_SLUG, f"spells {2 + len(tjs_stim.DUNGEON.hits)}", "sql-load")),
                            (harmless_hit, ("TJS", "106334 does no damage")),
                            (bad_spell_row, (f"{SPELL_SLUG}.sql", "line 6")),
                            (no_spell_rows, (f"{SPELL_SLUG}.sql", "no spell_dbc rows")),
                            (short_triggers, (f"{SLUGS[1]}.sql", "holds 9 creature rows", "not the 10", "StandTriggers")),
                            (long_triggers, (f"{SLUGS[1]}.sql", "holds 11 creature rows", "not the 10"))):
            with self.subTest(case=case.__name__):
                stage_tjs_world(self.layout)
                self.calls.clear()
                case()
                with self.assertRaises(LayoutError) as refused:
                    tjs_stim.run(self.layout, log=lambda _: None)
                for word in words:
                    self.assertIn(word, str(refused.exception))
                self.assertNotIn(("start",), self.calls)
                self.assertEqual(self.native.sent, [])
                self.assertFalse((Path(self.layout.data) / "runs").exists())

    def test_the_world_content_check_reads_the_dojo_s_own_world(self):
        self.report()
        asked = [c for c in mysql.Client.return_value.query.call_args_list if "COUNT(*)" in c.args[0]]
        self.assertTrue(asked)
        self.assertTrue(all(c.args[0].startswith("SELECT COUNT(*) FROM ") for c in asked))
        self.assertTrue(all("dojo_world" in tuple(c.args[1:]) + tuple(c.kwargs.values()) for c in asked))

    def test_a_gate_that_fails_fails_the_run(self):
        late = LINES | {"entrance": [clean()["entrance"][0].replace("bots_ms_max=12000", "bots_ms_max=31000")]}
        self.native = FakeNative(lines=late)
        report = self.report()
        self.assertEqual(self.verdicts(report)["G11"], "fail")
        self.assertFalse(report["ok"])
        self.assertNotIn("error", report)

    def test_s5_s_open_door_is_named_in_its_verdicts(self):
        """PM 2026-12-24: C4-S5 and C8-S5 say sha_door_open themselves, not only the run's error."""
        self.native = FakeNative(fail={"figments": "sha_door_open"})
        gates = {gate["name"]: gate for gate in self.report()["gates"]}
        for name in ("C4-S5", "C8-S5"):
            self.assertEqual(gates[name]["verdict"], "no data")
            self.assertIn("figments ended sha_door_open", gates[name]["detail"])

    def test_a_restart_prep_that_failed_is_never_restarted_into(self):
        self.native = FakeNative(fail={"restart-prep": "count_not_saved"})
        report = self.report()
        self.assertFalse(report["ok"])
        self.assertIn("count_not_saved", report["error"])
        self.assertEqual([c[0] for c in self.calls].count("start"), 1)
        self.assertEqual(self.starts()[-1], ["restart-prep"])
        verdicts = self.verdicts(report)
        self.assertEqual((verdicts["G9"], verdicts["G11"], verdicts["C4-S5"]), ("pass", "no data", "no data"))

    def test_a_player_on_the_live_realm_before_the_second_boot_stops_it_with_the_first_judged(self):
        self.live = [None, "owner online"]
        report = self.report()
        self.assertIn("owner online", report["error"])
        self.assertEqual([c[0] for c in self.calls].count("start"), 1)
        self.assertEqual(self.verdicts(report)["G7-S7"], "pass")
        self.assertTrue(report["stopped"])
        self.assertEqual(list(report["native_logs"]), SESSIONS[:1])


class NativeStimulusTest(unittest.TestCase):
    """`dojo tjs` itself (DojoTjsStimulus.cpp), which CI never compiles (only mod-dojo's disabled build): the replay
    makes the receive loop's two in-world calls in its order, the loader runs it, it answers the runner in the
    runner's words, and each stimulus reads what the design says, from the hook that sees it."""

    def native(self):
        self.assertTrue(NATIVE.exists(), "DojoTjsStimulus.cpp")
        return NATIVE.read_text(encoding="utf-8")

    def method(self, name):
        kinds = (r"void|bool|uint32|std::string|std::string_view|std::optional<S::Point>|std::optional<S::PathSpot>"
                 r"|S::Arrival|S::LiuHome")
        found = re.search(rf"^    (?:static )?(?:{kinds}) {name}\([^)]*\)(?: const)?\n    \{{\n(.*?)^    \}}$",
                          self.native(), re.M | re.S)
        self.assertIsNotNone(found, f"one {name} in DojoTjsStimulus.cpp")
        return found.group(1)

    def test_the_replay_makes_the_loop_s_in_world_calls_in_its_order(self):
        text = self.native()
        found = re.search(r"^std::string Replay\(Player\* \w+, WorldPacket& \w+\)\n\{\n(.*?)^\}$", text, re.M | re.S)
        self.assertIsNotNone(found, "one Replay(player, packet) in DojoTjsStimulus.cpp")
        body = found.group(1)
        self.assertIn("STATUS_LOGGEDIN", body)
        self.assertIn("IsInWorld()", body)
        self.assertLess(body.index("sScriptMgr->CanPacketReceive("), body.index("->Call("))
        comment = text[:found.start()].rsplit("\n\n", 1)[-1]
        for word in ("WorldSession.cpp:515-609", "020e207d", "AntiDOS"):
            self.assertIn(word, comment)

    def test_the_loader_runs_it_and_it_answers_the_runner_s_words(self):
        loader = (RUNTIME / "DojoRaid.cpp").read_text(encoding="utf-8")
        self.assertIn('#include "DojoTjsStimulus.h"', loader)
        self.assertIn("AddSC_dojo_tjs_stimulus();", loader)
        self.assertTrue((RUNTIME / "DojoTjsStimulus.h").exists(), "DojoTjsStimulus.h")
        text = self.native()
        self.assertEqual(text.count("void AddSC_dojo_tjs_stimulus()"), 3)  # the stimulus, and the disabled builds'
        for word in ('{ "tjs", commands }', '"dojo tjs: "', '"dojo-tjs "', '{ "kind", "dojo-tjs" }'):
            self.assertIn(word, text)

    def test_the_way_in_is_the_entrance_s_own_trigger_with_gm_mode_off(self):
        """IsWipe counts every player but game masters, so a GM fixture would wipe the moment it pulled."""
        login = self.method("Login")
        self.assertNotIn("GetMapEntranceTrigger", self.native())
        self.assertIn("GetAreaTriggerTeleport(S::EntranceTrigger)", login)
        self.assertIn("SetGameMaster(false)", login)

    def test_cleanup_logs_out_every_member_online_each_tick_from_home_and_restores_the_level(self):
        body = self.method("Logout")
        self.assertIn("S::PartyLogoutState(", body)
        self.assertIn("S::PartyStepOf(", body)
        self.assertIn("Dojo::LogoutRaidFixture(", body)
        self.assertLess(body.index("TeleportTo(0,"), body.index("Dojo::LogoutRaidFixture("))
        self.assertLess(body.index("PlayerUnbindInstance("), body.index("Dojo::LogoutRaidFixture("))
        cleanup = self.method("Cleanup")
        self.assertNotIn("Dojo::LogoutRaidFixture(", cleanup)
        self.assertIn("GiveLevel(uint8(FixtureLevel))", cleanup)

    def test_cleanup_resurrects_and_heals_every_member_before_the_trip_home(self):
        """#706 review r1 I3 (Codex P2): S5's killed bot, logged out dead, would make S6's Login refuse the party."""
        cleanup = self.method("Cleanup")
        member = cleanup[cleanup.index("if (Player* bot = Member(i))"):cleanup.index("bot->TeleportTo(")]
        for word in ("bot->ResurrectPlayer(1.0f);", "bot->SpawnCorpseBones();", "bot->CombatStop(true);",
                     "bot->SetFullHealth();"):
            self.assertIn(word, member)

    def test_s1_s_new_attempt_lost_after_the_reading_writes_its_wipe_line_as_a_fail(self):
        """#706 review r1 I4: once Liu was read back, a Liu that cannot be pulled again, or is gone, is the new attempt
        failing (phase2_again=0), never no data; before the reading it stays a named failure."""
        lost = self.method("LiuLost")
        self.assertIn("if (!wiped)", lost)
        self.assertIn("T::FormatWipeStim(true, summonsLeft, S::LiuBackMs(wipedMs, backMs, elapsed), false)", lost)
        self.assertIn("Note(", lost)
        self.assertLess(lost.index("Fail(why)"), lost.index("Line("))
        pull = self.method("LiuPull")
        for word in ('LiuLost("liu_missing")', 'LiuLost("liu_no_pull")'):
            self.assertIn(word, pull)
        self.assertNotIn('Fail("liu_', pull)
        phase2 = self.method("LiuPhase2")
        self.assertIn('LiuLost("liu_missing")', phase2)
        self.assertNotIn('Fail("liu_', phase2)

    def test_s1_reaches_phase_3_by_liu_s_own_thresholds_and_its_clock_starts_at_the_death(self):
        phase3 = self.method("LiuPhase3")
        self.assertIn("CountPctFromMaxHealth(30)", phase3)
        self.assertIn("Unit::DealDamage(player, liu,", phase3)
        self.assertNotIn("SetData(", phase3)
        wipe = self.method("Wipe")
        self.assertLess(wipe.index("Unit::Kill("), wipe.index("wipedMs = elapsed;"))
        back = self.method("LiuBack")
        for word in ("S::LiuBackWaitOver(", "S::LiuBackMs(", "S::LiuIsBack(LiuAt(", "LiuSummons("):
            self.assertIn(word, back)
        self.assertNotIn("wipedMs =", back)
        summons = self.method("LiuSummons")
        for word in ("L::NPC_YU_LON", "L::NPC_JADE_FIRE", "DragonWave"):
            self.assertIn(word, summons)

    def test_s1_reads_home_from_both_of_her_flags(self):
        """A23: the home test needs NOT_SELECTABLE and NON_ATTACKABLE both clear, whichever one she kept."""
        at = self.method("LiuAt")
        for word in ("IsAlive()", "IsInEvadeMode()", "HasUnitFlag(UNIT_FLAG_NOT_SELECTABLE)",
                     "HasUnitFlag(UNIT_FLAG_NON_ATTACKABLE)", "GetExactDist(liu->GetHomePosition())", "NOT_STARTED"):
            self.assertIn(word, at)

    def test_s1_waits_its_90_s_for_a_fight_that_never_ends_and_writes_it(self):
        """A23: a Liu still in her fight 90 s after the wipe is S1's reading, the whole wait, never no data."""
        wipe = self.method("Wipe")
        self.assertIn("S::LiuBackWaitOver(wipedMs, elapsed)", wipe)
        self.assertIn("NeverBack(", wipe)
        self.assertNotIn("Fail(", wipe)
        never = self.method("NeverBack")
        self.assertIn("T::FormatWipeStim(true, summons, S::LiuBackMs(wipedMs, std::nullopt, elapsed), false)", never)
        self.assertIn("NeverBack(", self.method("LiuBack"))
        self.assertNotRegex(self.native(), r"\bWipeMs\b")

    def test_mari_s_fixture_stands_where_every_volley_leaves_the_most_room(self):
        """stim-fix A: no stand straight ahead of her (her Bottom volley killed the fixture there); the Lib's stand
        from the live triggers she fires, the side spots and her pulse lines, landed on ground in her line of sight."""
        mari = self.method("Mari")
        self.assertNotIn("Beside(player, mari)", mari)
        self.assertIn("Stand(player, mari)", mari)
        stand = self.method("Stand")
        self.assertIn("GetCreatureListWithEntryInGrid(found, L::NPC_HYDROLANCE_TRIGGER, S::BottomReach)", stand)
        for word in ("L::NPC_HYDROLANCE_TRIGGER", "S::BottomReach", "S::SideSpots", "v.reach = P::MariReach;",
                     "S::MariStand(", "P::HydroFacing(uint32(P::HydroPhase::Bottom))",
                     "P::HydroFacing(uint32(P::HydroPhase::Left))", "P::HydroFacing(uint32(P::HydroPhase::Right))",
                     'Fail("no_clear_stand")', "Place(player, stand->at,"):
            self.assertIn(word, stand)
        self.assertLess(stand.index('Fail("no_clear_stand")'), stand.index("Place(player, stand->at,"))
        self.assertNotIn("NearTeleportTo(", stand)

    def test_mari_s_stand_sees_every_trigger_and_is_reached_before_its_facts(self):
        """#716 review r1 M4, M5: her triggers' grids loaded before the search, a short count failed before the stand;
        a refused teleport and one never reached fail by name, and the stand_* facts come only once it is reached."""
        stand = self.method("Stand")
        self.assertIn("mari->GetMap()->LoadGridsInRange(*mari, S::BottomReach);", stand)
        self.assertLess(stand.index("LoadGridsInRange("), stand.index("GetCreatureListWithEntryInGrid("))
        self.assertIn("if (triggers < StandTriggers)", stand)
        self.assertLess(stand.index('Fail("stand_triggers_short")'), stand.index("S::MariStand("))
        self.assertLess(stand.index("Place(player, stand->at,"), stand.index('Fail("stand_teleport_refused")'))
        facts = ("stand_offset", "stand_distance", "stand_clear", "stand_z", "stand_dz")
        for fact in facts:
            self.assertNotIn(f'facts["{fact}"]', stand)
        arrived = self.method("StandArrived")
        for fact in facts + ("stand_triggers",):
            self.assertIn(f'facts["{fact}"]', arrived)
        self.assertIn("standSent->at.z - mari->GetPositionZ()", arrived)
        mari = self.method("Mari")
        for word in ("Arrival(player)", 'Fail("stand_not_reached")', "StandArrived(mari)"):
            self.assertIn(word, mari)
            self.assertLess(mari.index(word), mari.index("Pulled("))
        start = self.method("Start")
        for word in ("sentTo.reset()", "standSent.reset()"):
            self.assertIn(word, start)

    def test_near_to_is_near_teleport_to_with_its_answer_kept(self):
        """#716 review r1 M5: a player's NearTeleportTo is DisableSpline and TeleportTo on its own map, whose answer it
        drops; NearTo makes the same call with the core's own options (the pinned span's, its flags at their
        defaults) and keeps the answer, and Place keeps the target for Arrival."""
        near = " ".join(self.method("NearTo").split())
        self.assertIn("player->DisableSpline();", near)
        self.assertIn("return player->TeleportTo(player->GetMapId(), x, y, z, orientation,", near)
        ours = set(re.search(r"orientation, ([^;]*)\);", near).group(1).split(" | "))
        core = " ".join(NEAR_TELEPORT.split())
        call = re.search(r"ToPlayer\(\)->TeleportTo\(GetMapId\(\), x, y, z, orientation, (.*?)\);", core).group(1)
        terms = re.findall(r"\((\w+) \? (\w+) : (\w+)\)|(TELE_TO_\w+)", call)
        defaults = {bare or other for _, _, other, bare in terms} - {"0"}  # every flag argument false
        self.assertEqual(ours, defaults)
        self.assertEqual(defaults, {"TELE_TO_NOT_LEAVE_COMBAT", "TELE_TO_NOT_LEAVE_TRANSPORT", "TELE_TO_NOT_UNSUMMON_PET"})
        place = self.method("Place")
        for word in ("NearTo(player, at.x, at.y, at.z, orientation)", "sentTo = at;", "sentMs = elapsed;"):
            self.assertIn(word, place)
        arrival = self.method("Arrival")
        self.assertIn("S::ArrivalOf(*sentTo,", arrival)
        self.assertIn("sentTo.reset();", arrival)
        landing = self.method("Landing")
        for word in ("GetHeight(", "INVALID_HEIGHT", "IsWithinLOS("):
            self.assertIn(word, landing)

    def test_mari_s_pull_lost_after_it_was_seen_is_never_mari_no_pull(self):
        """stim-fix A: once Pulled read true, losing it is fixture_died or mari_wiped, at once."""
        mari = self.method("Mari")
        self.assertIn("S::MariLoss(mariPulled, player->IsAlive())", mari)
        # #716 review r1 M3: a dead fixture once her pull was seen is fixture_died, before anything else is read.
        dead = "if (mariPulled && !player->IsAlive())"
        self.assertIn(dead, mari)
        self.assertIn("Fail(S::MariLoss(true, false));", mari)
        for later in ("player->SetFullHealth();", "Pulled("):
            self.assertLess(mari.index(dead), mari.index(later))
        self.assertIn("mariPulled || phaseMs >= EngageWaitMs", mari)
        self.assertLess(mari.index("S::MariLoss("), mari.index("mariPulled = true;"))
        self.assertNotIn('"mari_no_pull"', self.native())
        start = self.method("Start")
        for word in ("mariPulled = false", "placements = 0"):
            self.assertIn(word, start)

    def test_the_trial_s_fixture_stands_inside_the_core_s_melee_range(self):
        """stim-fix B: Strife cannot move, and Beside lands 2.67 yd short of melee for any reach; the fixture is placed
        by the Lib's reach, again from the next angle while out of range, and strife_out_of_reach after three."""
        swing = self.method("Swing")
        self.assertNotIn("Beside(", swing)
        self.assertIn("Melee(player, strife)", swing)
        for word in ("S::MeleeFailure(placements, true)", "S::MeleeFailure(placements, false)"):
            self.assertIn(word, swing)
            self.assertLess(swing.index(word), swing.index("player->AttackerStateUpdate("))
        self.assertIn("placements = 0;", swing)
        # #716 review r1 M5: a placement is read once it is reached, and one never reached costs its placement.
        self.assertLess(swing.index("Arrival(player)"), swing.index("IsWithinMeleeRange("))
        self.assertLess(swing.index("Arrival(player)"), swing.index("S::MeleeFailure(placements, false)"))
        # #716 review r1 M1, M7: no searcher size (GetNearPoint would add it to the distance), both reaches live.
        melee = " ".join(self.method("Melee").split())
        self.assertIn("foe->GetNearPoint(player, x, y, z, 0.0f, S::MeleeNear(player->GetCombatReach(), "
                      "foe->GetCombatReach()), S::MeleeAngle(foe->GetOrientation(), placements++));", melee)
        self.assertIn("if (!Place(player, S::Point{ x, y, z }, foe->GetAngle(x, y) + Pi))", melee)
        self.assertIn('Fail("melee_teleport_refused")', melee)
        self.assertNotIn("NearTeleportTo(", melee)

    def test_a_placement_whose_teleport_never_finishes_ends_by_its_own_name(self):
        """#716 review r1 M5: every tick is skipped while the fixture is being teleported, so Arrival never sees a
        teleport that is never acknowledged; past ArriveWaitMs the guard fails it by its placement's name, since no new
        placement can go while it is pending. Never the deadline."""
        update = self.method("Update")
        guard = update[update.index("if (player->IsBeingTeleported())"):]
        guard = guard[:guard.index('if (state == "enter")')]
        self.assertIn("S::ArrivalOf(*sentTo,", guard)
        self.assertIn("== S::Arrival::NotReached", guard)
        self.assertIn("Fail(NotReached());", guard)
        names = self.method("NotReached")
        for word in ("standSent", '"stand_not_reached"', '"kill"', '"residue_pool_not_reached"', '"sha_room"',
                     '"sha_room_not_reached"', '"melee_not_reached"'):
            self.assertIn(word, names)
        self.assertLess(update.index('Fail("tjs_deadline")'), update.index("if (player->IsBeingTeleported())"))

    def test_the_stall_clock_never_runs_through_a_placement_s_wait(self):
        """A placement may take ArriveWaitMs, up to three times, before a blow can land: StacksStalled's 10 s count
        from the fixture in place while no stack has risen, so a late arrival never reads stacks_stalled. S7 (a)'s
        reading still counts from the pull."""
        swing = " ".join(self.method("Swing").split())
        restart = "if (maxStack == 0) lastRiseMs = elapsed;"
        self.assertIn(restart, swing)
        self.assertLess(swing.index("S::MeleeFailure(placements, false)"), swing.index(restart))
        self.assertLess(swing.index(restart), swing.index("IsWithinMeleeRange("))
        self.assertEqual(swing.count("pullMs ="), 1)

    def test_only_mari_s_reach_is_a_constant_and_it_is_the_script_s(self):
        """#716 review r1 M7: the fixture's reach is read live; Mari's is P::MariReach, which her script holds her at."""
        self.assertNotIn("FixtureReach", STIM_H.read_text(encoding="utf-8"))
        self.assertNotIn("FixtureReach", self.native())
        wise = WISE_MARI.read_text(encoding="utf-8")
        for field in ("UNIT_FIELD_BOUNDINGRADIUS", "UNIT_FIELD_COMBATREACH"):
            self.assertIn(f"me->SetFloatValue({field}, MariReach);", wise)

    def test_liu_s_phase_3_leads_each_run_by_the_lib(self):
        """stim-fix C: the Sha's quick kill goes on through her beaten blow, as s7 b does, not to Liu's own kill."""
        phase3 = self.method("LiuPhase3")
        self.assertIn("S::AfterLiuPhase3(start.kind, start.boss)", phase3)
        for literal in ('Phase("kill")', 'Phase("wipe")', 'Phase("liu_beaten")'):
            self.assertNotIn(literal, phase3)

    def test_every_liu_fight_that_never_ends_writes_what_holds_her(self):
        """stim-fix D: the next run names the holder. Her combat, engagement, evade, react state, root, combat
        references by the other's entry, threat list size and Yu'lon's, on a fight or a return that never comes
        to its end and liu_not_done; ids and counts only."""
        facts = self.method("LiuFacts")
        for word in ("IsInCombat()", "IsEngaged()", "IsInEvadeMode()", "GetReactState()", "UNIT_STATE_ROOT",
                     "GetPvECombatRefs()", "GetPvPCombatRefs()", "GetThreatListSize()", "L::DATA_YU_LON_GUID",
                     "GetBossState(L::DATA_LIU)", 'facts["liu_state"]'):
            self.assertIn(word, facts)
        self.assertNotIn("GetName(", facts)
        never = self.method("NeverBack")  # both of S1's waits that end without her
        self.assertLess(never.index("LiuFacts(map);"), never.index('facts["liu_home_at_end"]'))
        self.assertLess(never.index('facts["liu_home_at_end"]'), never.index("Line("))
        beaten = self.method("LiuBeaten")
        self.assertLess(beaten.index("LiuFacts(map);"), beaten.index('Fail("liu_not_done")'))

    def test_the_stand_s_side_spots_are_wise_mari_s_own(self):
        """The Left and Right volleys' spots in the Lib, which cannot include mod-leeroy, are WiseMari.cpp's, in order."""
        number = r"(-?\d+(?:\.\d+)?)f"
        script = WISE_MARI.read_text(encoding="utf-8")
        spots = []
        for side in ("HydrolanceLeft", "HydrolanceRight"):
            block = re.search(rf"Position const {side}\[5\] =\n\{{\n(.*?)\n\}};", script, re.S)
            self.assertIsNotNone(block, side)
            spots += re.findall(rf"\{{ {number}, {number}, {number} \}}", block.group(1))
        self.assertEqual(len(spots), 10)
        lib = re.search(r"SideSpots = \{\{\n(.*?)\n\}\};", STIM_H.read_text(encoding="utf-8"), re.S)
        self.assertIsNotNone(lib, "SideSpots in DojoTjsStim.h")
        mirrored = re.findall(rf"\{{ {number}, {number}, {number} \}}", lib.group(1))
        self.assertEqual([tuple(map(float, s)) for s in mirrored], [tuple(map(float, s)) for s in spots])

    def test_s3_puts_the_boss_s_auras_on_before_the_blow_and_reads_each_caster_s_entry(self):
        kill = self.method("Kill")
        self.assertLess(kill.index("P::PlayerAuras("), kill.index("clock.Killed("))
        self.assertLess(kill.index("clock.Killed("), kill.index("LeaveHazards("))
        sample = self.method("Sample")
        for word in ("GetCasterGUID()", "T::FormatQuickKillStim(", "clock.SampleDue("):
            self.assertIn(word, sample)
        for moment in ("BubbleBurst", "L::SPELL_SHA_CORRUPTION_2", "BoundsOfReality"):
            self.assertIn(moment, self.native())

    def test_s3_s_fourth_water_dies_by_a_blow_that_leaves_its_pool(self):
        """A26: Unit::Kill skips the water's DamageTaken, which is what splits it and leaves its Sha Residue pool. Only
        the quick kill's fourth water dies by damage, once its jump ended (the core never sets UNIT_STATE_JUMPING, so
        by its spline), and who struck it is printed from the death hook."""
        mari = self.method("Mari")
        self.assertIn("start.kind == S::Kind::QuickKill && watersDead == MariWaters - 1", mari)
        self.assertIn("water->movespline->Finalized()", mari)
        self.assertIn("Unit::DealDamage(player, water, water->GetHealth());", mari)
        self.assertLess(mari.index("Finalized()"), mari.index("Unit::DealDamage(player, water,"))
        self.assertIn("Unit::Kill(player, water);", mari)
        for word in ("Seen::Death", "++watersDead;", 'facts["water_killers"]'):
            self.assertIn(word, mari)
        text = self.native()
        self.assertNotIn("UNIT_STATE_JUMPING", text)
        self.assertIn('#include "MoveSpline.h"', text)
        self.assertIn("UNITHOOK_ON_UNIT_DEATH", text)
        self.assertRegex(text, r"void OnUnitDeath\(Unit\* unit, Unit\* killer\) override\n    \{[^}]*"
                               r"L::NPC_CORRUPT_LIVING_WATER")
        self.assertIn("watersDead = 0", self.method("Start"))

    def test_mari_s_waters_droplets_are_the_split_ones_and_only_hers(self):
        """A26: the droplets a dying water leaves are 56658, summoned by it; the dungeon's own stay."""
        text = self.native()
        self.assertIn("MariDroplet = 56658;", text)
        self.assertRegex(WISE_MARI.read_text(encoding="utf-8"), r"NPC_CORRUPT_DROPLET_SPLIT = 56658\b")
        droplets = self.method("KillDroplets")
        for word in ("LivingList(mari, MariDroplet)", "GetSummonerGUID().GetEntry() == L::NPC_CORRUPT_LIVING_WATER",
                     "Unit::Kill(player, droplet)"):
            self.assertIn(word, droplets)
        self.assertIn("KillDroplets(player, mari);", self.method("Mari"))
        self.assertNotIn("L::NPC_CORRUPT_DROPLET", text)

    def test_s3_s_mari_dies_with_the_fixture_in_a_live_pool(self):
        """A26: Sha Residue is a persistent area aura, which AddAura cannot put on (aura_not_landed): the fixture steps
        into the nearest live pool and the kill waits for the aura, to G9's 5 s."""
        text = self.native()
        self.assertIn("ShaResidue = 106653;", text)
        self.assertRegex(WISE_MARI.read_text(encoding="utf-8"), r"SPELL_SHA_RESIDUE = 106653,")
        pool = self.method("InPool")
        for word in ("start.boss != Boss::Mari", "S::NearestPool(", "Place(player,", "Arrival(player)",
                     "player->HasAura(ShaResidue)", "S::PoolFailure(", 'facts["pool_yards"]', "poolSent"):
            self.assertIn(word, pool)
        self.assertNotIn("AddAura(", pool)
        kill = self.method("Kill")
        self.assertLess(kill.index("InPool(player)"), kill.index("clock.KillDue("))
        self.assertIn('facts["pool_yards_at_kill"]', kill)
        self.assertLess(kill.index('facts["pool_yards_at_kill"]'), kill.index("clock.Killed("))
        # No aura that only a pool gives is ever put on by hand; the rest still are, in the kill's own tick.
        self.assertRegex(kill, r"if \(caster && !OnlyFromPool\(spell\)\)\s*caster->AddAura\(spell, player\);")
        self.assertRegex(text, r"bool OnlyFromPool\(uint32 spell\)\n\{[^}]*SPELL_EFFECT_PERSISTENT_AREA_AURA")
        self.assertIn("poolSent = false", self.method("Start"))

    def test_s4_forces_the_variant_before_the_scroll_dies_and_reads_it_back(self):
        story = self.method("Story")
        forced = story.index("SetData(L::DATA_LOREWALKER_FORCED_VARIANT,")
        self.assertLess(forced, story.index("Unit::Kill(player, scroll)"))
        self.assertIn("GetData(L::DATA_LOREWALKER_VARIANT)", self.native())
        reset = self.method("Reset")
        for word in ("GetData(L::DATA_SCROLL_BACKS)", "GetData(L::DATA_SCROLL_BACK_PATH)", "S::ResetReadMs("):
            self.assertIn(word, reset)

    def test_s4_reads_the_foes_gone_on_their_own_clock_and_the_returns_after_a_hold(self):
        """#706 review r1 I1 and M5: "foes gone within 10 s" is its own reading, not the settled tick's; the Scroll's
        returns are read once more a hold after the reset settled, so a second tjs_scroll_back is seen."""
        reset = self.method("Reset")
        self.assertIn("foesGoneMs = elapsed;", reset)
        self.assertIn("wipe.foesGoneMs = S::ResetReadMs(wipedMs, foesGoneMs, elapsed);", reset)
        self.assertIn("ReturnsHoldMs", reset)
        self.assertLess(reset.index("ReturnsHoldMs"), reset.index("wipe.scrollBacks = "))

    def test_s4_s_slow_case_needs_the_object_gone_before_the_wipe_and_never_loots(self):
        decay = self.method("Decay")
        self.assertLess(decay.index("S::DecayWaitOver("), decay.index("S::LorewalkerFailure(true, true, true)"))
        self.assertLess(decay.index("S::LorewalkerFailure(true, true, true)"), decay.index("Unit::Kill("))
        text = self.native()
        for word in ("CMSG_LOOT", "SendLoot(", "AutoStoreLoot("):
            self.assertNotIn(word, text)
        self.assertIn("S::DeadSeconds(", text)

    def test_s7a_swings_are_the_fixture_s_own_melee_and_the_hooks_see_each_stack_and_cast(self):
        swing = self.method("Swing")
        self.assertIn("player->AttackerStateUpdate(strife", swing)
        self.assertNotIn("DealDamage(", swing)
        text = self.native()
        for word in ("UNITHOOK_ON_AURA_APPLY", "UNITHOOK_MODIFY_HEAL_RECEIVED", "UNITHOOK_MODIFY_SPELL_DAMAGE_TAKEN",
                     "IntensityStack = 113315", "UltimatePower = 113309", "ReleaseDoubt = 106112",
                     "TouchOfNothingness = 106113", "Nothingness = 106228", "BoundsOfReality = 117665",
                     "BubbleBurst = 106612", "S::StacksStalled(", "S::UltimateMs("):
            self.assertIn(word, text)

    def test_s7a_reads_intensity_itself_a_second_after_the_first_blow_that_landed(self):
        """PM 2026-12-24: the next stall names its cause. A blow landed when Strife's health is lower right after it;
        Intensity's own aura is 113316, never its stack."""
        text = self.native()
        self.assertIn("IntensityProc = 113316;", text)
        self.assertRegex(LOREWALKER.read_text(encoding="utf-8"), r"SPELL_INTENSITY = 113316,")
        swing = self.method("Swing")
        self.assertRegex(swing, r"uint32 const before = strife->GetHealth\(\);\n"
                                r"\s*player->AttackerStateUpdate\(strife\);\n"
                                r"\s*intensity\.Blow\(strife->GetHealth\(\) < before, InFight\(strife\), elapsed\);")
        self.assertIn("if (!intensityOn && S::IntensityDue(intensity.firstMs, elapsed))", swing)
        self.assertIn("intensityOn = strife->HasAura(IntensityProc);", swing)
        # Before any return a stall or a lost reach could take, so the receipt has it with a failure too.
        self.assertLess(swing.index("S::IntensityDue("), swing.index("if (sentTo)"))
        self.assertIn('facts["intensity_on"]', swing)
        for word in ("intensity = {}", "intensityOn.reset()", "ultimateAura = false"):
            self.assertIn(word, self.method("Start"))

    def test_s7a_s_stall_is_a_failing_line_only_with_blows_in_his_fight_and_no_intensity(self):
        """PM 2026-12-24, gate rule B: the library decides (TestTjsStim.cpp), from a sample each update, before any
        return and before a blow could pull him back, and once more as the stall is read."""
        swing = " ".join(self.method("Swing").split())
        sample = "WatchIntensity(strife);"
        self.assertEqual(swing.count(sample), 2)
        self.assertLess(swing.index(sample), swing.index("if (sentTo)"))
        self.assertIn("if (S::StacksStalled(lastRiseMs, elapsed)) { WatchIntensity(strife); "
                      "if (std::string_view const why = intensity.StallFailure(); !why.empty()) { Fail(why); return; } "
                      "WriteS7a(uint32(elapsed - pullMs), S::UltimateShortMs, intensityAfter); }", swing)
        self.assertEqual(" ".join(self.method("WatchIntensity").split()),
                         "intensity.Sample(maxStack > 0 || strife->HasAura(IntensityProc) || "
                         "strife->HasAura(IntensityStack), InFight(strife));")
        self.assertEqual(" ".join(self.method("InFight").split()),
                         "return foe->IsAlive() && foe->IsEngaged() && !foe->IsInEvadeMode();")

    def test_s7a_s_line_says_whether_ultimate_power_s_aura_was_on_him(self):
        """A23: seen by the aura hook, on every line S7 (a) writes."""
        swing = " ".join(self.method("Swing").split())
        self.assertIn("else if (e.seen == Seen::AuraApply && e.spell == UltimatePower) ultimateAura = true;", swing)
        self.assertEqual(swing.count("WriteS7a("), 4)
        self.assertEqual(self.native().count("T::FormatS7aStim("), 1)
        self.assertIn("casts, ultimateAura, intensityOn, intensity.blows, intensity.SinceFirstMs(elapsed))",
                      " ".join(self.method("WriteS7a").split()))
        self.assertRegex(self.native(), r"spell != IntensityStack && spell != BoundsOfReality && "
                                        r"spell != TouchOfNothingness &&\s+spell != UltimatePower")

    def test_s7b_s_dead_fixture_is_fixture_died_never_a_reading(self):
        """Gate audit: a fixture dead in the watch used to be healed and read on."""
        doubt = self.method("Doubt")
        dead = 'if (!player->IsAlive()) { Fail("fixture_died"); return; }'
        self.assertIn(dead, doubt)
        self.assertLess(doubt.index(dead), doubt.index("KeepWhole(player);"))

    def test_every_stimulus_prints_the_fixture_s_weapon_skill_once(self):
        """PM 2026-12-24: once per stimulus, as he logs in."""
        login = self.method("Login")
        for word in ('facts["weapon_skill"] = player->GetBaseWeaponSkillValue(BASE_ATTACK);',
                     'facts["weapon_skill_max"] = player->GetMaxSkillValueForLevel();'):
            self.assertIn(word, login)
        self.assertEqual(self.native().count('facts["weapon_skill"]'), 1)

    def test_s2_reads_the_saved_count_and_the_instance_it_kept(self):
        self.assertIn("S::PrepFailure(", self.method("Courtyard"))
        self.assertIn("GetData(L::DATA_COURTYARD_KILLS)", self.method("Courtyard"))
        text = self.native()
        for word in ('"instance_lost"', "S::LiuMs(", "S::CourtyardPrepKills", "S::CourtyardKills"):
            self.assertIn(word, text)

    def test_s2_s_lost_count_writes_the_restart_line_never_no_data(self):
        """#706 review r2 N1: a restart short of its 17th kill with a count other than nine is the reading failing."""
        courtyard = self.method("Courtyard")
        self.assertIn("start.kind == S::Kind::Restart && S::CountLost(killsSaved)", courtyard)
        self.assertLess(courtyard.index("S::CountLost(killsSaved)"), courtyard.index('Fail("courtyard_short")'))
        self.assertIn("T::FormatRestartStim(killsSaved, twinOpen, exitsOpen, uint32(S::LiuWaitMs))", courtyard)

    def test_s7a_waits_only_while_its_reading_can_pass_and_writes_a_short_cast(self):
        """#706 review r2 N2 and N3: a recast or a stack left is written at once; a cast before the 10th stack is
        written past every bar, not stacks_stalled."""
        swing = self.method("Swing")
        self.assertIn("casts == 1 && intensityAfter == 0 && strife->HasAura(UltimatePower)", swing)
        self.assertIn("S::UltimateShortMs", swing)
        self.assertLess(swing.index("S::UltimateShortMs"), swing.index("intensity.StallFailure()"))

    def test_s5_kills_a_member_55_s_after_the_first_bounds_and_counts_touch_holders_from_the_hooks(self):
        text = self.native()
        for word in ("S::KillAfterFirstBoundsMs", "S::FigmentsFailure(", ".Application(", ".Sample(",
                     "T::FormatFigmentsStim("):
            self.assertIn(word, text)

    def test_s5_ends_the_first_bounds_by_its_figments(self):
        """A30: the last figment is kept whole until its turn, and what is read against the Sha is written, whatever it
        is, before a death can end the case."""
        case = " ".join(self.method("FirstBounds").split())
        self.assertIn("seen.auraUp = sha->HasAura(BoundsOfReality); seen.figmentsAlive = uint32(own.size()); "
                      "seen.figmentsMade = figments.Made(); seen.lost = !player->IsAlive();", case)
        self.assertIn("Player* bot = Member(i); seen.lost |= !bot || !bot->IsAlive();", case)
        self.assertIn("switch (boundsEnd.Next(elapsed, seen))", case)
        self.assertIn("case S::BoundsEnd::Step::KillAllButOne: for (std::size_t i = 1; i < own.size(); ++i) "
                      "Unit::Kill(player, own[i]); break;", case)
        self.assertIn("figment->SetFullHealth();", case)
        line = case.index("if (boundsEnd.Settled()) Line(T::FormatBoundsStim(figments.Living(), figments.Made(), "
                          "boundsEnd.Held(), boundsEnd.BackMs(), boundsEnd.FightsMs(), "
                          "S::ReasonName(boundsEnd.Reason())));")
        for why in ("fixture_died", "party_lost"):
            self.assertLess(line, case.index(f'Fail("{why}")'), why)
        figments = " ".join(self.method("Figments").split())
        self.assertLess(figments.index("figments.Figment("), figments.index("FirstBounds(player, sha);"))
        self.assertLess(figments.index("sha->SetFullHealth();"), figments.index("FirstBounds(player, sha);"))

    def test_s5_reads_his_return_in_the_tick_of_the_last_kill(self):
        """His script ends the Bounds within the kill: read a tick later, a slow tick would count against him."""
        self.assertIn("case S::BoundsEnd::Step::KillLast: { for (Creature* figment : own) Unit::Kill(player, figment); "
                      "S::BoundsSeen after; after.auraUp = sha->HasAura(BoundsOfReality); "
                      "after.figmentsMade = figments.Made(); boundsEnd.Next(elapsed, after); break; }",
                      " ".join(self.method("FirstBounds").split()))

    def test_s5_hears_why_the_bounds_ended(self):
        """A30's reason: his evade and the aura's running out come from their hooks, his own only, and are read with
        the tick that sees the aura and the figments gone. How the aura went doesn't show an evade: his cleanup takes
        it off as his script's end does."""
        case = " ".join(self.method("FirstBounds").split())
        heard = ("for (Heard const& e : fresh) { if (e.unit != sha->GetGUID()) continue; "
                 "seen.evaded |= e.seen == Seen::Evade; "
                 "seen.expired |= e.seen == Seen::AuraExpire && e.spell == BoundsOfReality; "
                 "seen.fought |= e.seen == Seen::Blow && IsMember(e.other, player); }")
        self.assertIn(heard, case)
        self.assertLess(case.index(heard), case.index("switch (boundsEnd.Next("))
        text = " ".join(self.native().split())
        for hook in ("UNITHOOK_ON_AURA_REMOVE", "UNITHOOK_ON_UNIT_ENTER_EVADE_MODE"):
            self.assertIn(hook, text)
        self.assertIn("void OnAuraRemove(Unit* unit, AuraApplication* application, AuraRemoveMode mode) override { "
                      "if (!listening.load(std::memory_order_acquire) || mode != AURA_REMOVE_BY_EXPIRE || "
                      "!application || !application->GetBase() || application->GetBase()->GetId() != BoundsOfReality "
                      "|| !InTemple(unit)) return; "
                      "Record({ Seen::AuraExpire, BoundsOfReality, unit->GetGUID(), ObjectGuid::Empty, 0 }); }", text)
        self.assertIn("void OnUnitEnterEvadeMode(Unit* unit, uint8 /*evadeReason*/) override { "
                      "if (!listening.load(std::memory_order_acquire) || !unit || "
                      "unit->GetEntry() != L::NPC_SHA_OF_DOUBT || !InTemple(unit)) return; "
                      "Record({ Seen::Evade, 0, unit->GetGUID(), ObjectGuid::Empty, 0 }); }", text)

    def test_s5_goes_on_when_another_hand_killed_the_figments(self):
        """Nothing is read of that Bounds, and nothing is wrong with the second: its reading (C4, C8) goes on, and the
        report says why the first has no line."""
        case = " ".join(self.method("FirstBounds").split())
        self.assertIn('else if (boundsEnd.Gone()) facts["first_bounds"] = "figments_gone";', case)
        self.assertNotIn('Fail("figments_gone")', case)
        self.assertIn("if (firstBoundsMs && !boundsEnd.Settled() && !boundsEnd.Gone()) { FirstBounds(player, sha); "
                      "if (!failure.empty()) return; }", " ".join(self.method("Figments").split()))

    def test_each_s5_reads_its_own_first_bounds(self):
        self.assertIn("figments = S::BoundsFigments(); boundsEnd = S::BoundsEnd();", " ".join(self.native().split()))

    def test_wither_will_is_his_own_spell(self):
        script = WISE_MARI.with_name("ShaOfDoubt.cpp").read_text(encoding="utf-8")
        his, = re.findall(r"SPELL_WITHER_WILL = (\d+),", script)
        self.assertIn(f"constexpr uint32 WitherWill = {his};", self.native())

    def test_the_sha_s_blows_and_wither_will_are_heard(self):
        """What counts as fighting again: a blow at a member, or Wither Will begun on one. Touch of Nothingness is put
        on with AddAura, never cast, and doesn't count."""
        text = " ".join(self.native().split())
        self.assertIn("UNITHOOK_MODIFY_MELEE_DAMAGE", text)
        hook, = re.findall(r"void ModifyMeleeDamage\(.*?\n    \}\n", self.native(), re.S)
        flat = " ".join(hook.split())
        self.assertIn("attacker->GetEntry() != L::NPC_SHA_OF_DOUBT", flat)
        self.assertIn("!target->IsPlayer()", flat)
        self.assertIn("Record({ Seen::Blow, 0, attacker->GetGUID(), target->GetGUID(), 0 });", flat)
        begun, = re.findall(r"void OnSpellPrepare\(.*?\n    \}\n", self.native(), re.S)
        self.assertIn("if (info->Id == WitherWill) { Unit* target = spell->m_targets.GetUnitTarget(); "
                      "Record({ Seen::Blow, info->Id, caster->GetGUID(), "
                      "target ? target->GetGUID() : ObjectGuid::Empty, 0 }); return; }", " ".join(begun.split()))

    def test_s5_s_figments_belong_to_the_cast_that_made_them(self):
        """#818 review I2: 117665 is channeled, so its aura goes up an update after its figments are made. Its cast's
        start, heard with the living then, opens the wave; the aura only makes it a Bounds."""
        hook, = re.findall(r"void OnSpellPrepare\(.*?\n    \}\n", self.native(), re.S)
        flat = " ".join(hook.split())
        self.assertIn("(info->Id != BubbleBurst && info->Id != BoundsOfReality && info->Id != WitherWill) || "
                      "!InTemple(caster)", flat)
        self.assertIn("info->Id == BoundsOfReality ? LivingPlayers(caster->GetMap()) : 0u", flat)
        living, = re.findall(r"\nuint32 LivingPlayers\(Map\* map\)\n\{\n(.*?)\n\}\n", self.native(), re.S)
        self.assertIn("if (p->IsAlive() && !p->IsGameMaster()) ++living;", " ".join(living.split()))
        case = " ".join(self.method("Figments").split())
        self.assertIn("if (e.spell != BoundsOfReality || e.unit != sha->GetGUID()) continue; "
                      "if (e.seen == Seen::Prepare) figments.Cast(e.value); "
                      "else if (e.seen == Seen::AuraApply) figments.Up();", case)
        self.assertIn("if (figments.Count() && !firstBoundsMs) firstBoundsMs = elapsed; "
                      "else if (figments.Count() > 1 && !secondBoundsMs)", case)
        self.assertIn("partyLost = !player->IsAlive();", case)
        self.assertIn("if ((!bot || !bot->IsAlive()) && party[i] != killedGuid) partyLost = true;", case)
        self.assertLess(case.index("figments.Cast("), case.index("figments.Figment("))
        self.assertIn("T::FormatFigmentsStim(figments.Living(), figments.Made(),", case)
        self.assertNotIn("BoundsSeen(", case)

    def test_s5_s_party_gathers_in_his_room_before_the_pull(self):
        """A25: his door shuts at the pull, and a member outside drew him past his leash. The fixture goes in first,
        out of his aggro; the four are teleported to it; then he is pulled."""
        self.assertIn('Phase(start.kind == S::Kind::Figments ? "sha_room" : "sha_pull");', self.method("FreeSha"))
        room = self.method("ShaRoom")
        for word in ("Place(player, S::ShaRoomSpot,", 'Fail("sha_room_teleport_refused")', "Arrival(player)",
                     'Fail("sha_room_not_reached")', 'Phase("party");'):
            self.assertIn(word, room)
        self.assertIn('Phase(start.kind == S::Kind::Figments ? "room_check" : "bounds");', self.method("ShaPull"))
        update = self.method("Update")
        for state, call in (("sha_room", "ShaRoom(player, map)"), ("room_check", "RoomCheck(player, map)")):
            self.assertIn(f'else if (state == "{state}") {call};', update)

    def test_s5_starts_only_with_all_five_inside_and_the_door_shut(self):
        """A25: it says who is outside, by guid, or that the door stood open; the touches of those seconds count."""
        check = self.method("RoomCheck")
        for word in ("S::InsideRoom(", "Table().shaDoor.front()", "S::RoomFailure(", 'facts["outside_room"]',
                     "GetCounter()", 'Phase("figments");', "SettleMs", "ReadTouches();"):
            self.assertIn(word, check)
        self.assertIn("ReadTouches();", self.method("Figments"))
        text = self.native()
        self.assertIn("data.id == L::GO_DOOR_SHA_OF_DOUBT", text)
        self.assertIn("t.shaDoor.size() != 1", text)

    def test_his_leash_in_the_lib_is_the_script_s(self):
        leash, = re.findall(r"constexpr float EvadeRange = (\d+\.\d+)f;", SHA_OF_DOUBT.read_text(encoding="utf-8"))
        self.assertIn(f"inline constexpr float ShaLeashYards = {leash}f;", STIM_H.read_text(encoding="utf-8"))
        self.assertIn("S::ShaLeashYards", self.method("RoomCheck"))

    def test_s6_puts_the_party_on_the_way_through_dalaran_to_the_portal(self):
        """A25: no spot within 30 yd of niche 7 is a straight walk (no_party_spot); 30 yd of real path is what S6 tests,
        or the longest there is. The path's length and the straight distance are printed."""
        spot = self.method("PartySpot")
        for word in ("PathGenerator path(player);", "S::DalaranLanding", "PATHFIND_NORMAL", "path.GetPath()",
                     "S::AlongPath(", "BehindYards"):
            self.assertIn(word, spot)
        behind = self.method("Behind")
        for word in ("PartySpot(player)", 'facts["party_path_yards"]', 'facts["party_straight_yards"]',
                     "InTrigger(niche,", 'Fail("no_party_spot")'):
            self.assertIn(word, behind)
        self.assertNotIn("Candidates(", behind)

    def test_s6_s_portal_that_moves_nobody_writes_its_line(self):
        """Gate audit: a dead portal read as no data; it is G11 failing (arrived=0)."""
        fire = self.method("Fire")
        self.assertIn("S::EntranceFailure(true, members)", fire)
        self.assertRegex(fire, r"if \(!teleported\)\s*\{\s*NeverArrived\(\);\s*return;")
        never = self.method("NeverArrived")
        for word in ("watching.store(false,", 'facts["arrived"] = false;',
                     "T::FormatEntranceStim(false, 0.0f, 0, 0, NoExit, false)", 'Phase("cleanup");'):
            self.assertIn(word, never)
        self.assertIn("NeverArrived();", self.method("Watch"))

    def test_s6_reads_the_level_message_from_the_packet_hook_and_refuses_without_its_triggers(self):
        text = self.native()
        for word in ("SERVERHOOK_ON_PACKET_SENT", "SMSG_AREA_TRIGGER_MESSAGE", "LANG_LEVEL_MINREQUIRED",
                     '"trigger_missing"', "GetAreaTriggerTeleport(S::ExitTrigger)", "mop_tjs_on",
                     "ApplyInstanceStrategies(L::MapId"):
            self.assertIn(word, text)
        self.assertIn("S::StayedPut(", self.method("Refused79"))
        self.assertIn('"trigger_missing"', self.method("Start"))

    def test_s6_refuses_at_start_unless_the_level_message_s_print_mode_is_1(self):
        """#706 review r1 M1: LANG_LEVEL_MINREQUIRED goes out as an area-trigger message in print mode 1 only."""
        start = self.method("Start")
        self.assertIn("CONFIG_DUNGEON_ACCESS_REQUIREMENTS_PRINT_MODE", start)
        self.assertIn('"print_mode_not_1"', start)
        self.assertIn('#include "World.h"', self.native())

    def test_s3_s_sha_dies_with_his_bounds_still_on(self):
        """#706 review r1 M6: the design's moment is the Sha killed while 117665 is on him."""
        kill = self.method("Kill")
        self.assertIn("HasAura(BoundsOfReality)", kill)
        self.assertLess(kill.index('"bounds_gone"'), kill.index("Unit::Kill(player, target)"))

    def test_s7a_counts_casts_until_the_first_aura_is_gone(self):
        """#706 review r1 M7: "one cast while its aura holds" is read to the aura's end, capped, never 30 s short."""
        self.assertNotIn("UltimateHoldMs", self.native())
        swing = self.method("Swing")
        self.assertIn("UltimateCapMs", swing)
        self.assertIn('"ultimate_held"', swing)

    def test_s6_s_receipt_names_what_the_replay_changed(self):
        text = self.native()
        self.assertRegex(text, r"PlayerbotsMgr::instance\(\)\.AddPlayerbotData\(\w+, false\)")
        for word in ("fixture_playerbot_mgr_added", "antidos_skipped", "fixture_playerbot_mgr_unsafe",
                     "fixture_playerbot_mgr_gone", "Playerbots.cpp:159"):
            self.assertIn(word, text)


class CliTest(unittest.TestCase):
    def test_realm_tjs_stim_runs_the_stimuli_and_exits_on_their_verdict(self):
        from leeroy_dojo import __main__ as entry
        from test_realm import Synthetic
        synthetic = Synthetic()
        self.addCleanup(synthetic.close)
        layout_path = synthetic.write()
        for ok, code in ((True, 0), (False, 1)):
            with self.subTest(ok=ok), patch.object(tjs_stim, "run", return_value={"ok": ok, "out": "x"}) as run:
                self.assertEqual(entry.main(["realm", "--layout", str(layout_path), "tjs-stim"]), code)
                self.assertEqual(run.call_count, 1)
        with patch.object(tjs_stim, "run", side_effect=LayoutError("mod-leeroy on")):
            self.assertEqual(entry.main(["realm", "--layout", str(layout_path), "tjs-stim"]), 1)


if __name__ == "__main__":
    unittest.main()
