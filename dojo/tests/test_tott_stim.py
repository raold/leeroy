"""`realm tott-stim`: the Throne of the Tides gate's in-world stimuli (S1-S4, S6) on a stopped dojo realm with
mod-leeroy off, in three boots: the wipe, a quick kill of each boss and the defense system's restart-prep; then S2's
restart and the sentries' prep; then S4's look at door 4 and the elevator. G8, G9, G11 and C3's S4 half are judged from
their lines."""

import json
import re
import shutil
import struct
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from instance_lines import boot_log
from leeroy_dojo.realm import basis, mysql, stim, tott, tott_stim
from leeroy_dojo.realm.layout import LayoutError

DEFENSE, SENTRIES = 41, 42
LINES = {
    "wipe": ["dojo_tott_stim name=wipe gossip_back_ms=20000 phase2=1 left_over=0"],
    "elevator": ["dojo_tott_stim name=elevator members=4 reached=4 slowest_ms=6000"],
    "restart-prep": [],
    "restart": ["dojo_tott_stim name=restart ulthok_summoned=1 engaged=1 forced=0"],
    "sentries-prep": [],
    "sentries": ["dojo_tott_stim name=sentries door4_open=1 corruptions=0"],
    **{f"quickkill {b}": [f"dojo_tott_stim name=quickkill boss={b} kill_ms=4000 auras_left=0"] for b in tott.BOSSES},
}
LINES["quickkill ozumat"] = ["dojo_tott_regen unit=sapper max=1000 half=500 after=500 ms=3050",
                             "dojo_tott_regen unit=ozumat max=9000 half=4500 after=4500 ms=3000",
                             *LINES["quickkill ozumat"]]
FACTS = {"restart-prep": {"instance": DEFENSE}, "sentries-prep": {"instance": SENTRIES}}
ORDER = ([["wipe"]] + [["quickkill", b] for b in tott.BOSSES] + [["restart-prep"]] +
         [["restart", str(DEFENSE)], ["sentries-prep"], ["sentries", str(SENTRIES)], ["elevator"]])
SESSIONS = ["before-restarts", "defense-restart", "sentries-restart"]

# AzerothCore (GPL-2.0), src/server/game/Server/WorldSession.cpp at 020e207d, lines 515-574: WorldSession::Update's
# receive loop to the end of its in-world branch, whose two calls S6's native replay makes (DojoTottStimulus.cpp).
RECEIVE_LOOP = """    while (m_Socket && _recvQueue.next(packet, updater))
    {
        _recvQueueCount.fetch_sub(1, std::memory_order_relaxed);
        _recvQueueBytes.fetch_sub(packet->size(), std::memory_order_relaxed);

        OpcodeClient opcode = static_cast<OpcodeClient>(packet->GetOpcode());
        ClientOpcodeHandler const* opHandle = opcodeTable[opcode];

        METRIC_DETAILED_TIMER("worldsession_update_opcode_time", METRIC_TAG("opcode", opHandle->Name));
        LOG_DEBUG("network", "message id {} ({}) under READ", opcode, opHandle->Name);

        WorldSession::DosProtection::Policy const evaluationPolicy = AntiDOS.EvaluateOpcode(*packet, currentTime);
        switch (evaluationPolicy)
        {
            case WorldSession::DosProtection::Policy::Kick:
            case WorldSession::DosProtection::Policy::Ban:
                processedPackets = MAX_PROCESSED_PACKETS_IN_SAME_WORLDSESSION_UPDATE;
                break;
            case WorldSession::DosProtection::Policy::BlockingThrottle:
                requeuePackets.push_back(packet);
                deletePacket = false;
                processedPackets = MAX_PROCESSED_PACKETS_IN_SAME_WORLDSESSION_UPDATE;
                break;
            default:
                break;
        }

        if (evaluationPolicy == WorldSession::DosProtection::Policy::Process
            || evaluationPolicy == WorldSession::DosProtection::Policy::Log)
        {
            try
            {
                switch (opHandle->Status)
                {
                case STATUS_LOGGEDIN:
                    if (!_player)
                    {
                        // skip STATUS_LOGGEDIN opcode unexpected errors if player logout sometime ago - this can be network lag delayed packets
                        //! If player didn't log out a while ago, it means packets are being sent while the server does not recognize
                        //! the client to be in world yet. We will re-add the packets to the bottom of the queue and process them later.
                        if (!m_playerRecentlyLogout)
                        {
                            //requeuePackets.push_back(packet);
                            //deletePacket = false;

                            LOG_DEBUG("network", "Delaying processing of message with status STATUS_LOGGEDIN: No players in the world for account id {}", GetAccountId());
                        }
                    }
                    else if (_player->IsInWorld())
                    {
                        if (!sScriptMgr->CanPacketReceive(this, *packet))
                            break;

                        opHandle->Call(this, *packet);
                        LogUnprocessedTail(packet);
                    }

                    // lag can cause STATUS_LOGGEDIN opcodes to arrive after the player started a transfer
                    break;
                case STATUS_LOGGEDIN_OR_RECENTLY_LOGGOUT:
"""
WORLD_SESSION = "src/server/game/Server/WorldSession.cpp"
RUNTIME = Path(__file__).resolve().parents[2] / "modules" / "mod-dojo" / "src" / "Runtime"
NATIVE = RUNTIME / "DojoTottStimulus.cpp"


SCRIPTED_CREATURE = "src/server/game/AI/ScriptedAI/ScriptedCreature.cpp"
# BossAI::_Reset's opening in the dojo core (020e207d, ScriptedCreature.cpp:648-656): a dead or engaged boss is left
# alone, so a pull that lands before a freshly loaded boss's first Update (its JustRespawned, hence Reset) is never set
# back. Every BossAI start the ToT and BRC stimuli make on a loaded grid relies on it.
BOSS_RESET = """void BossAI::_Reset()
{
    if (!me->IsAlive())
        return;

    if (me->IsEngaged())
        return;

    """


def write_core(root, loop=RECEIVE_LOOP, boss_reset=BOSS_RESET):
    """A core tree whose WorldSession.cpp holds `loop` inside WorldSession::Update, and whose ScriptedCreature.cpp
    holds `boss_reset` as BossAI::_Reset's opening."""
    path = Path(root) / WORLD_SESSION
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("void WorldSession::Update(uint32 diff, PacketFilter& updater)\n{\n" + loop +
                    "                    break;\n    }\n}\n", encoding="utf-8")
    scripted = Path(root) / SCRIPTED_CREATURE
    scripted.parent.mkdir(parents=True, exist_ok=True)
    scripted.write_text(boss_reset + "me->SetCombatPulseDelay(0);\n    me->ResetLootMode();\n}\n", encoding="utf-8")
    return path


def held(sql, *args, **kwargs):
    """A dojo world that holds every row a SELECT COUNT(*) ... IN (...) asks for."""
    listed = re.search(r" IN \(([^)]*)\)", sql)
    return [[str(len(listed.group(1).split(",")) if listed else 0)]]


def damage_rows(spells):
    """A spell_dbc row for each spell, with school damage as its first effect."""
    return "".join(f"INSERT INTO `spell_dbc` (`ID`, `Effect_1`) VALUES ({spell}, 2);\n" for spell in spells)


def spell_dbc(rows) -> bytes:
    """A made-up Spell.dbc of 3.3.5a's shape: {spell: {a field's number: its value}}."""
    out = [struct.pack("<4s4I", b"WDBC", len(rows), 234, 936, 1)]
    for spell, fields in rows.items():
        out.append(struct.pack("<234I", *(({0: spell} | fields).get(n, 0) for n in range(234))))
    return b"".join(out) + b"\0"


def stage_world(layout, slugs, hits=()):
    """A dungeon's world content as its stimuli need it loaded: one --sql-out file a slug, each with one creature row,
    and the `hits` spells in the last, in the dojo's sql folder, a dojo world (the patched mysql.Client) that holds
    every row they name, and its Spell.dbc, with one harmless spell."""
    layout.assets = str(Path(layout.data) / "assets")
    dbc = Path(layout.assets) / "dbc"
    dbc.mkdir(parents=True, exist_ok=True)
    (dbc / "Spell.dbc").write_bytes(spell_dbc({17: {}}))
    folder = Path(layout.data) / "sql"
    folder.mkdir(parents=True, exist_ok=True)
    for n, slug in enumerate(slugs, 1):
        (folder / f"{slug}.sql").write_text(f"INSERT INTO `creature` (`guid`, `id`) VALUES ({9000 + n}, 1);\n"
                                            + (damage_rows(hits) if n == len(slugs) else ""), encoding="utf-8")
    layout.schemas = dict(world="dojo_world")
    mysql.Client.return_value.query.side_effect = held


class FakeNative:
    """`dojo tott` as the native stimulus answers it: each logs in, then ends done with its lines and facts."""

    def __init__(self, lines=None, refuse=(), fail=(), facts=None, failed_lines=None):
        self.lines = LINES if lines is None else lines
        self.refuse, self.fail = dict(refuse), dict(fail)
        self.facts = FACTS if facts is None else facts
        self.failed_lines = failed_lines or {}  # the lines of a stimulus that also failed
        self.sent = []
        self.entered = []  # (name, argument, instance) of each stimulus since the last boot's logs were kept
        self.trial = None

    def command(self, text):
        self.sent.append(text)
        words = text.split()
        if text.startswith("dojo tott start "):
            key = words[3] if words[3] in ("restart", "sentries") else " ".join([words[3]] + words[5:])
            if key in self.refuse:
                return f"dojo tott: {self.refuse[key]}"
            arg = words[5] if words[5:] else None
            facts = self.facts.get(key, {"instance": int(arg) if key in ("restart", "sentries") else
                                         len(self.entered) + 1})
            self.trial = dict(key=key, name=words[3], token=words[4], polls=0, facts=facts)
            self.entered.append((words[3], arg, facts.get("instance", 0)))
            return "dojo tott: started"
        if text == "dojo tott status":
            t = self.trial
            t["polls"] += 1
            out = dict(kind="dojo-tott", format=1, stimulus=t["name"], token=t["token"], state="login", failure="",
                       notes=[], lines=[], facts={}, elapsed_ms=t["polls"] * 500, cleanup=False)
            if t["polls"] == 1:
                return "dojo-tott " + json.dumps(out)
            key = t["key"]
            return "dojo-tott " + json.dumps(out | dict(
                state="done", failure=self.fail.get(key, ""), cleanup=True, facts=t["facts"],
                lines=self.failed_lines.get(key, []) if key in self.fail else self.lines[key]))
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
        self.world_session = write_core(root / "core")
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
        self.live = []  # the live realm's answers to each presence check, in order; None (empty) once they run out
        patches = dict(
            running=patch.object(tott_stim.world, "running", side_effect=lambda _: self.running),
            preflight=patch.object(tott_stim.world, "preflight", return_value={"ok": True}),
            identity=patch.object(tott_stim.mysql, "verify_identity"),
            client=patch.object(tott_stim.mysql, "Client"),
            source=patch.object(basis, "read", return_value=(dict(revisions=dict(source="b"), judge="b"), {})),
            merges=patch.object(basis, "merges", return_value=[]),
            rows=patch.object(basis, "rows", return_value={}),
            accounts=patch.object(tott_stim.offline, "_fixture_accounts"),
            fixture=patch.object(tott_stim.offline, "prepare_fixture", side_effect=self.prepare),
            logs=patch.object(tott_stim.offline, "retain_runtime_logs", side_effect=self.keep_logs),
            presence=patch.object(tott_stim.presence, "owner_offline", side_effect=self.presence),
            start=patch.object(tott_stim.world, "start", side_effect=self.start),
            stop=patch.object(tott_stim.world, "stop", side_effect=self.stop),
            ra=patch.object(tott_stim.world, "ra", side_effect=self.ra),
            sleep=patch.object(tott_stim.time, "sleep"))
        for p in patches.values():
            p.start()
        self.addCleanup(patch.stopall)
        stage_world(self.layout, ("throne-of-the-tides", "throne-of-the-tides-creatures"), tott_stim.DUNGEON.hits)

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
        return boot_log("tott", entered)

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
        report = tott_stim.run(self.layout, log=lambda _: None)
        on_disk = json.loads((Path(report["out"]) / "report.json").read_text(encoding="utf-8"))
        self.assertEqual(on_disk["ok"], report["ok"])
        return report

    def starts(self):
        return [t.split()[3:4] + t.split()[5:] for t in self.native.sent if t.startswith("dojo tott start ")]

    def verdicts(self, report):
        return {g["name"]: g["verdict"] for g in report["gates"]}

    def test_runs_every_stimulus_in_three_boots_and_judges_g8_g9_g11_and_c3_s4(self):
        report = self.report()
        self.assertTrue(report["ok"], report)
        self.assertEqual(self.starts(), ORDER)
        self.assertEqual([(g["name"], g["verdict"]) for g in report["gates"]],
                         [("G8", "pass"), ("G9", "pass"), ("G11", "pass"), ("C3-S4", "pass")])
        self.assertEqual(report["kind"], "dojo-tott-stim")
        self.assertIn("G10", report["scope"])
        self.assertTrue(report["stopped"])

    def test_the_world_restarts_into_each_prepared_instance(self):
        self.report()
        self.assertEqual([c[0] for c in self.calls], ["presence", "start", "ra", "stop", "logs",
                                                      "presence", "start", "ra", "stop", "logs",
                                                      "presence", "start", "ra", "stop", "logs"])
        stops = [c[1] for c in self.calls if c[0] == "stop"]
        sent = [t.split()[3] for t in self.native.sent[:stops[0]] if t.startswith("dojo tott start ")]
        self.assertEqual(sent[-1], "restart-prep")
        sent = [t.split()[3] for t in self.native.sent[stops[0]:stops[1]] if t.startswith("dojo tott start ")]
        self.assertEqual(sent, ["restart", "sentries-prep"])
        self.assertEqual(self.native.sent[stops[1]:][0].split()[3], "sentries")

    def test_each_boot_waits_for_an_empty_live_realm_and_keeps_its_own_logs(self):
        report = self.report()
        self.assertEqual([c[1:] for c in self.calls if c[0] == "presence"], [(False, "ToT stimuli")] * 3)
        self.assertEqual([c[1:] for c in self.calls if c[0] == "logs"], [(s, False) for s in SESSIONS])
        self.assertEqual(report["native_logs"], {s: {"Server.log": s} for s in SESSIONS})

    def test_each_token_is_its_own_and_fits_the_native_rule(self):
        self.report()
        tokens = [t.split()[4] for t in self.native.sent if t.startswith("dojo tott start ")]
        self.assertEqual(len(set(tokens)), len(tokens))
        for token in tokens:
            self.assertRegex(token, r"^tott-[a-z0-9-]{1,59}$")

    def test_refused_with_mod_leeroy_on_or_under_the_foundation_overlay_before_any_change(self):
        for overlay, text in ((None, "Leeroy.Enable = 1\n"), (None, ""),
                              ("brc-foundation-stim", "Leeroy.Enable = 0\n")):
            with self.subTest(overlay=overlay, text=text):
                self.leeroy.write_text(text, encoding="utf-8")
                self.layout.rules_overlay = overlay
                with self.assertRaises(LayoutError):
                    tott_stim.run(self.layout, log=lambda _: None)
                self.assertEqual(self.calls, [])

    def test_refused_before_any_change_when_the_cores_receive_loop_changed(self):
        changed = RECEIVE_LOOP.replace("opHandle->Call(this, *packet);",
                                       "sScriptMgr->OnPacketReceived(this, *packet);\nopHandle->Call(this, *packet);", 1)
        write_core(Path(self.layout.roots["core"]), changed)
        with self.assertRaises(LayoutError) as refused:
            tott_stim.run(self.layout, log=lambda _: None)
        self.assertIn(WORLD_SESSION, str(refused.exception))
        self.assertEqual(self.calls, [])
        self.assertEqual(self.native.sent, [])

    def test_a_gate_that_fails_fails_the_run(self):
        late = LINES | {"elevator": ["dojo_tott_stim name=elevator members=4 reached=4 slowest_ms=31000"]}
        self.native = FakeNative(lines=late)
        report = self.report()
        self.assertEqual(self.verdicts(report), {"G8": "pass", "G9": "pass", "G11": "fail", "C3-S4": "pass"})
        self.assertFalse(report["ok"])
        self.assertNotIn("error", report)

    def test_a_sentries_prep_that_failed_is_never_restarted_into(self):
        self.native = FakeNative(fail={"sentries-prep": "sentries_alive"})
        report = self.report()
        self.assertFalse(report["ok"])
        self.assertIn("sentries_alive", report["error"])
        self.assertEqual([c[0] for c in self.calls].count("start"), 2)
        self.assertEqual(self.starts()[-1], ["sentries-prep"])
        # S6 runs in the last boot, after S4's restart, so a failed prep leaves G11 unread too.
        self.assertEqual(self.verdicts(report), {"G8": "pass", "G9": "pass", "G11": "no data", "C3-S4": "no data"})

    def test_a_door_4_that_stayed_shut_in_the_prep_is_judged_a_fail(self):
        """PM 2026-12-24, rule B: the prep stops the restart into its instance, and its line still fails C3's half."""
        shut = "dojo_tott_stim name=sentries door4_open=0 corruptions=3"
        self.native = FakeNative(fail={"sentries-prep": "door4_not_opened"}, failed_lines={"sentries-prep": [shut]})
        report = self.report()
        self.assertIn("door4_not_opened", report["error"])
        self.assertEqual(self.verdicts(report), {"G8": "pass", "G9": "pass", "G11": "no data", "C3-S4": "fail"})

    def test_a_player_on_the_live_realm_before_the_last_boot_stops_it_with_the_rest_judged(self):
        self.live = [None, None, "owner online"]
        report = self.report()
        self.assertIn("owner online", report["error"])
        self.assertEqual([c[0] for c in self.calls].count("start"), 2)
        self.assertEqual(self.verdicts(report)["G8"], "pass")
        self.assertEqual(self.verdicts(report)["C3-S4"], "no data")
        self.assertTrue(report["stopped"])
        self.assertEqual(list(report["native_logs"]), SESSIONS[:2])

    DIED = "fixture_died by=40577 spell=0 at_ms=14350"

    def ran(self, stamp, *stimuli, commits="a", file="report.json"):
        """An earlier stimulus run's folder, named by its time: each stimulus's name, argument, failure and lines."""
        folder = self.layout.data / "runs" / f"202612{stamp}_120000-tott-stim-0000{stamp}"
        folder.mkdir(parents=True)
        cases = [dict(name=name, arg=arg, observation=dict(state="done", failure=failure, lines=list(lines))) | more
                 for name, arg, failure, lines, more in ((*s, {})[:5] for s in stimuli)]
        (folder / file).write_text(json.dumps(dict(kind="dojo-tott-stim", source=self.source(commits), stimuli=cases)),
                                   encoding="utf-8")
        return folder

    def source(self, commits):
        return dict(revisions=dict(source=commits * 40), judge="b")

    def booted(self):
        """Whether a run started its world: its refusal is the test's to read."""
        self.calls.clear()
        self.native = FakeNative()
        basis.read.return_value = (dict(self.source("a"), judge="c"), {})  # another judge is no new build
        try:
            self.assertTrue(self.report()["ok"])
        except LayoutError as refused:
            self.assertNotIn(("start",), self.calls)
            return str(refused)
        return None

    def cleared(self):
        for folder in (self.layout.data / "runs").glob("*"):
            shutil.rmtree(folder)

    def test_a_stimulus_without_a_reading_twice_in_a_row_stops_the_third_run(self):
        """PM, 2026-12-30: a setup fault must not be run again until it passes. The restart's argument is each run's own
        instance, and a run that never began it, or was cut short before its report, changes nothing."""
        once, again = ("restart", 7, self.DIED, ()), ("restart", 9, "ulthok_trigger_not_entered", ())
        for name, runs in (("a row", (dict(stimuli=[once]), dict(stimuli=[again]))),
                           ("one between that never began it",
                            (dict(stimuli=[once]), dict(stimuli=[("wipe", None, "", LINES["wipe"])]),
                             dict(stimuli=[again]))),
                           ("the last cut short", (dict(stimuli=[once]), dict(stimuli=[again], file="progress.json"))),
                           ("a boss", (dict(stimuli=[("quickkill", "ulthok", self.DIED, ())]),) * 2)):
            with self.subTest(name):
                self.cleared()
                folders = [self.ran(f"{20 + n}", *run.pop("stimuli"), **run) for n, run in
                           enumerate(dict(run) for run in runs)]
                refused = self.booted()
                self.assertIsNotNone(refused, "a third run started")
                self.assertIn("quickkill-ulthok" if name == "a boss" else "restart", refused)
                for folder in (folders[0], folders[-1]):
                    self.assertIn(folder.name, refused)
                self.assertIn("again.json", refused)

    def test_only_the_same_stimulus_of_one_build_in_a_row_stops_a_run(self):
        fault, read = ("restart", 7, self.DIED, ()), ("restart", 8, "", LINES["restart"])
        failing = ("restart", 9, "late", ("dojo_tott_stim name=restart ulthok_summoned=1 engaged=0 forced=1",))
        for name, runs in (("once", ([fault],)), ("a reading between", ([fault], [read], [fault])),
                           ("a reading since", ([fault], [fault], [read])),
                           ("two steps", ([fault], [("wipe", None, "neptulon_missing", ())])),
                           ("two bosses", ([("quickkill", "ulthok", "a", ())], [("quickkill", "nazjar", "a", ())])),
                           ("its line beside the fault", ([fault], [failing])),
                           ("a void one", ([fault], [(*fault, dict(void="the owner came online"))]))):
            with self.subTest(name):
                self.cleared()
                for n, stimuli in enumerate(runs):
                    self.ran(f"{20 + n}", *stimuli)
                self.assertIsNone(self.booted())
        with self.subTest("another build"):
            self.cleared()
            self.ran("20", fault, commits="b")
            self.ran("21", fault)
            self.assertIsNone(self.booted())

    def last_poll(self, state, lines=()):
        """What a crash or a lost connection leaves of a stimulus under way: its last poll."""
        return ("restart", 8, None, (), dict(observation=dict(state=state, failure="", lines=list(lines))))

    def test_a_stimulus_cut_off_without_its_line_has_no_reading_either(self):
        """PM, 2026-12-30: a stimulus that crashes the server must not be repeated until it passes. Its last poll has an
        empty failure, which counted as a reading."""
        fault, cut = ("restart", 7, self.DIED, ()), self.last_poll("engage")
        at_once = ("restart", 8, None, (), dict(observation=None))  # gone before the first poll
        for name, runs, said in (("between two faults", ([fault], [cut], [fault]), "cut off in engage"),
                                 ("twice", ([cut], [cut]), "cut off in engage"),
                                 ("at its start", ([fault], [at_once]), "cut off at its start")):
            with self.subTest(name):
                self.cleared()
                for n, stimuli in enumerate(runs):
                    self.ran(f"{20 + n}", *stimuli)
                refused = self.booted()
                self.assertIsNotNone(refused, "a further run started")
                self.assertIn(said, refused)

    def test_a_prep_step_or_a_stimulus_with_its_line_is_no_fault(self):
        prep = ("restart-prep", None, "", ())  # done, and it has no line
        lined = self.last_poll("cleanup", LINES["restart"])
        fault = ("restart", 7, self.DIED, ())
        never_began = ("restart", 8, None, (), dict(observation=None, refused="fixture_busy"))
        for name, runs in (("two preps", ([prep], [prep])), ("cut off after its line", ([fault], [lined])),
                           ("a refused start", ([fault], [never_began]))):
            with self.subTest(name):
                self.cleared()
                for n, stimuli in enumerate(runs):
                    self.ran(f"{20 + n}", *stimuli)
                self.assertIsNone(self.booted())
        with self.subTest("killed with the runner"):  # nobody knows how it would have ended
            self.cleared()
            self.ran("20", fault)
            self.ran("21", ("restart", 8, None, (), dict(observation=None)), file="progress.json")
            self.assertIsNone(self.booted())

    def test_a_run_the_machine_s_guard_held_says_nothing_but_uses_the_word_up(self):
        """PM, 2026-12-30: two holds by the guard must not block the third run. A held run is void whatever is in it."""
        def held(folder):
            (folder / "guard-void.json").write_text("{", encoding="utf-8")  # whatever is in it

        fault, cut = ("restart", 7, self.DIED, ()), self.last_poll("engage")
        for day in ("20", "21"):
            held(self.ran(day, cut))
        self.assertIsNone(self.booted())
        self.cleared()
        first, last = self.ran("20", fault), self.ran("22", fault)
        held(self.ran("21", ("restart", 8, "", LINES["restart"])))
        self.assertIsNotNone(self.booted(), "a held reading between two faults")
        (last / "again.json").write_text(json.dumps(dict(runs=[first.name, last.name], by="PM", reason="moved")),
                                         encoding="utf-8")
        held(self.ran("23", fault))
        self.assertIsNotNone(self.booted(), "a word that a held run has used up")

    def test_a_run_nobody_can_read_stops_the_next_until_a_person_has_cleared_it(self):
        """PM, 2026-12-30: refuse, as the sets do. Passed over, it would hide its fault and leave a used word valid."""
        fault = ("restart", 7, self.DIED, ())

        def broken(day, *files):
            folder = self.ran(day, fault)
            (folder / "report.json").unlink()
            for file in files:
                (folder / file).write_text("{", encoding="utf-8")
            return folder

        def clear(folder, **changed):
            said = dict(run=folder.name, by="PM", reason="the disk was full, it began nothing") | changed
            (folder / "cleared.json").write_text(json.dumps(said), encoding="utf-8")

        broken("20")  # neither file: it began nothing that anyone knows of
        self.assertIsNone(self.booted())
        for name, files in (("both broken", ("report.json", "progress.json")), ("no report", ("progress.json",)),
                            ("no progress", ("report.json",))):
            with self.subTest(name):
                self.cleared()
                folder = broken("20", *files)
                refused = self.booted()
                self.assertIsNotNone(refused, "a run started over it")
                self.assertIn(folder.name, refused)
                self.assertIn("cleared.json", refused)
        for name, changed in (("another run's", dict(run="another")), ("no reason", dict(reason=" ")),
                              ("nobody's", dict(by=None))):
            with self.subTest(name):
                clear(folder, **changed)
                self.assertIsNotNone(self.booted())
        clear(folder)
        self.assertIsNone(self.booted())
        with self.subTest("a used word"):
            self.cleared()
            first, last = self.ran("20", fault), self.ran("21", fault)
            (last / "again.json").write_text(json.dumps(dict(runs=[first.name, last.name], by="PM", reason="moved")),
                                             encoding="utf-8")
            clear(broken("22", "report.json"))
            self.assertIsNotNone(self.booted(), "a word that an unreadable run has used up")
        with self.subTest("held"):
            self.cleared()
            (broken("20", "report.json") / "guard-void.json").write_text("{}", encoding="utf-8")
            self.assertIsNone(self.booted())

    def test_two_restarts_of_one_run_are_two_stimuli(self):
        """Stonecore restarts into two prepared instances in one run; only their places tell them apart."""
        fault, read = ("restart", 7, self.DIED, ()), ("restart", 8, "", LINES["restart"])
        for name, runs in (("both in one run", ([fault, fault],)),
                           ("the first, then the second", ([fault, read], [read, fault]))):
            with self.subTest(name):
                self.cleared()
                for n, stimuli in enumerate(runs):
                    self.ran(f"{20 + n}", *stimuli)
                self.assertIsNone(self.booted())
        with self.subTest("the second in both"):
            self.cleared()
            for day in ("20", "21"):
                self.ran(day, read, fault)
            self.assertIn("restart (no. 2)", self.booted() or "a third run started")

    def test_a_written_word_that_names_both_runs_lets_exactly_one_more_go(self):
        """PM, 2026-12-30: one again.json, one more run. It lies in the build's newest run, so the next one uses it up,
        even one that never began the stimulus."""
        def word(folder, **changed):
            said = dict(runs=[first.name, last.name], by="PM", reason="the sentinel's path is moved") | changed
            (folder / "again.json").write_text(json.dumps(said), encoding="utf-8")

        first, last = (self.ran(day, ("restart", 7, self.DIED, ())) for day in ("20", "21"))
        word(first)
        self.assertIsNotNone(self.booted(), "a word in the older run")
        for name, changed in (("one run", dict(runs=[last.name])), ("a third", dict(runs=[last.name, "another"])),
                              ("no reason", dict(reason=" ")), ("nobody's", dict(by=None))):
            with self.subTest(name):
                word(last, **changed)
                self.assertIsNotNone(self.booted())
        (last / "again.json").write_text("yes", encoding="utf-8")
        self.assertIsNotNone(self.booted(), "a file that can't be read")
        word(last)
        between = self.ran("22", ("wipe", None, "", LINES["wipe"]))
        self.assertIsNotNone(self.booted(), "a word that a run has used up")
        word(between)
        self.assertIsNone(self.booted())


class ReceiveLoopPinTest(unittest.TestCase):
    """S6 replays the receive loop's in-world calls on a socketless session (CanPacketReceive, then the opcode's
    handler), skipping only its AntiDOS evaluation: the run reads the dojo realm's core and refuses a loop that
    changed since 020e207d, so a step the core adds there shows up before the replay can miss it."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.core = Path(self.temp.name) / "core"

    def refusal(self, loop):
        write_core(self.core, loop)
        return stim.core_pin_refusal(self.core, tott_stim.RECEIVE_LOOP)

    def test_the_pin_matches_the_core_it_was_taken_from(self):
        self.assertIsNone(self.refusal(RECEIVE_LOOP))
        self.assertIn(tott_stim.RECEIVE_LOOP, tott_stim.DUNGEON.core_pins)
        self.assertEqual(tott_stim.RECEIVE_LOOP.path, WORLD_SESSION)

    def test_comments_and_spacing_change_nothing(self):
        respaced = "\n".join("  " + line.strip() + "  // here" if "opHandle->Call" in line else line.strip()
                             for line in RECEIVE_LOOP.splitlines()) + "\n"
        self.assertIsNone(self.refusal("/* the loop */\n" + respaced))

    def test_a_step_added_removed_or_moved_refuses(self):
        cases = {
            "added": RECEIVE_LOOP.replace("opHandle->Call(this, *packet);",
                                          "sScriptMgr->OnPacketReceived(this, *packet); opHandle->Call(this, *packet);", 1),
            "removed": RECEIVE_LOOP.replace("AntiDOS.EvaluateOpcode(*packet, currentTime)",
                                            "WorldSession::DosProtection::Policy::Process", 1),
            "moved": RECEIVE_LOOP.replace("if (!sScriptMgr->CanPacketReceive(this, *packet))\n                            break;\n\n"
                                          "                        opHandle->Call(this, *packet);",
                                          "opHandle->Call(this, *packet);\n"
                                          "                        if (!sScriptMgr->CanPacketReceive(this, *packet))\n"
                                          "                            break;", 1),
        }
        for name, loop in cases.items():
            with self.subTest(name=name):
                self.assertNotEqual(loop, RECEIVE_LOOP)
                why = self.refusal(loop)
                self.assertIsNotNone(why)
                self.assertIn(WORLD_SESSION, why)

    def test_a_missing_file_or_loop_refuses(self):
        self.assertIn(WORLD_SESSION, stim.core_pin_refusal(self.core, tott_stim.RECEIVE_LOOP))
        self.assertIsNotNone(self.refusal(RECEIVE_LOOP.replace("while (m_Socket", "while (m_socket", 1)))
        self.assertIsNotNone(self.refusal(RECEIVE_LOOP.replace("case STATUS_LOGGEDIN_OR_RECENTLY_LOGGOUT:", "", 1)))


class BossResetPinTest(unittest.TestCase):
    """Only Neptulon's start waits for his first Update (GossipSettled): every other start the stimuli make on a
    freshly loaded grid is a BossAI pull, which a late Reset leaves alone because BossAI::_Reset returns at once for a
    dead or engaged boss. The run reads the dojo realm's core and refuses an opening that changed since 020e207d, so a
    core move that drops that guard stops the stim before a gate reads a pull it set back."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.core = Path(self.temp.name) / "core"

    def refusal(self, opening):
        write_core(self.core, boss_reset=opening)
        return stim.core_pin_refusal(self.core, tott_stim.BOSS_RESET)

    def test_the_pin_matches_the_core_it_was_taken_from(self):
        self.assertIsNone(self.refusal(BOSS_RESET))
        self.assertIn(tott_stim.BOSS_RESET, tott_stim.DUNGEON.core_pins)
        self.assertEqual(tott_stim.BOSS_RESET.path, SCRIPTED_CREATURE)

    def test_comments_and_spacing_change_nothing(self):
        respaced = "/* reset */\n" + BOSS_RESET.replace("if (me->IsEngaged())", "if (me->IsEngaged())  // pulled", 1)
        self.assertIsNone(self.refusal(respaced.replace("    ", "\t")))

    def test_either_guard_dropped_or_changed_refuses(self):
        cases = {
            "dead guard dropped": BOSS_RESET.replace("    if (!me->IsAlive())\n        return;\n\n", "", 1),
            "engaged guard dropped": BOSS_RESET.replace("    if (me->IsEngaged())\n        return;\n\n", "", 1),
            "engaged guard narrowed": BOSS_RESET.replace("me->IsEngaged()", "me->IsInCombat()", 1),
        }
        for name, opening in cases.items():
            with self.subTest(name=name):
                self.assertNotEqual(opening, BOSS_RESET)
                why = self.refusal(opening)
                self.assertIsNotNone(why)
                self.assertIn(SCRIPTED_CREATURE, why)

    def test_a_missing_file_or_function_refuses(self):
        self.assertIn(SCRIPTED_CREATURE, stim.core_pin_refusal(self.core, tott_stim.BOSS_RESET))
        self.assertIsNotNone(self.refusal(BOSS_RESET.replace("BossAI::_Reset", "BossAI::Reset", 1)))



class NativeStimulusTest(unittest.TestCase):
    """`dojo tott` itself (DojoTottStimulus.cpp), which CI compiles only in its disabled build: the replay makes the
    receive loop's two in-world calls in the loop's order, the loader runs the stimulus, it answers the runner in the
    runner's words, and S6's receipt names what the stimulus changed to replay a client's packet."""

    def native(self):
        self.assertTrue(NATIVE.exists(), "DojoTottStimulus.cpp")
        return NATIVE.read_text(encoding="utf-8")

    def test_the_replay_makes_the_loop_s_in_world_calls_in_its_order(self):
        text = self.native()
        found = re.search(r"^std::string Replay\(Player\* \w+, WorldPacket& \w+\)\n\{\n(.*?)^\}$", text, re.M | re.S)
        self.assertIsNotNone(found, "one Replay(player, packet) in DojoTottStimulus.cpp")
        body = found.group(1)
        self.assertIn("STATUS_LOGGEDIN", body)
        self.assertIn("IsInWorld()", body)
        self.assertLess(body.index("sScriptMgr->CanPacketReceive("), body.index("->Call("))
        comment = text[:found.start()].rsplit("\n\n", 1)[-1]
        for word in ("WorldSession.cpp:515-609", "020e207d", "AntiDOS"):
            self.assertIn(word, comment)

    def test_the_loader_runs_it_and_it_answers_the_runner_s_words(self):
        loader = (RUNTIME / "DojoRaid.cpp").read_text(encoding="utf-8")
        self.assertIn('#include "DojoTottStimulus.h"', loader)
        self.assertIn("AddSC_dojo_tott_stimulus();", loader)
        text = self.native()
        self.assertEqual(text.count("void AddSC_dojo_tott_stimulus()"), 3)  # the stimulus, and the disabled builds'
        for word in ('{ "tott", commands }', '"dojo tott: "', '"dojo-tott "', '{ "kind", "dojo-tott" }'):
            self.assertIn(word, text)

    def method(self, name):
        found = re.search(rf"^    (?:void|bool|json) {name}\([^)]*\)\n    \{{\n(.*?)^    \}}$", self.native(), re.M | re.S)
        self.assertIsNotNone(found, f"one {name} in DojoTottStimulus.cpp")
        return found.group(1)

    def test_neptulon_s_gossip_waits_for_his_settle_from_his_load(self):
        """His first Update after his load or return runs his Reset: the gossip comes only once 2 s and 3 world ticks
        (a full pass of the dungeon map, MapMgr's step 2, every third tick) have passed since the tick he was loaded
        or seen back, never before the teleport beside him."""
        gossip = self.method("Gossip")
        first = gossip.index("if (First())")
        for reset in ("settleFrom = phaseMs;", "settleTicks = 0;"):  # both in First()'s block: each attempt's own
            self.assertLess(first, gossip.index(reset))
            self.assertLess(gossip.index(reset), gossip.index("return;", first))
        self.assertLess(gossip.index("return;", first), gossip.index("++settleTicks;"))
        settled = gossip.index("S::GossipSettled(phaseMs - settleFrom, settleTicks)")
        self.assertLess(gossip.index("++settleTicks;"), settled)
        self.assertLess(gossip.index("S::GossipSettled("), gossip.index("CMSG_GOSSIP_HELLO"))
        self.assertLess(gossip.index("if (!started)"), gossip.index("startedMs = elapsed;"))

    def test_an_undone_start_is_named_with_its_state_its_phase_and_one_clock(self):
        held = self.method("StartHeld")
        for word in ("S::StartHeldFailure(", "== IN_PROGRESS", "player->IsAlive()", 'facts["ozumat_state_after_start"]',
                     "S::EncounterStateName(encounter)", 'facts["start_undone_phase"] = state;',
                     'facts["start_undone_ms"] = elapsed - startedMs;', "uint32 const encounter"):
            self.assertIn(word, held)
        self.assertLess(held.index('facts["start_undone_phase"] = state;'), held.index("Undone(why);"))

    def test_s1_writes_its_line_whenever_the_second_attempt_goes_wrong(self):
        """PM 2026-12-24, rule B: what follows the wipe is what S1 tests, so a Neptulon who is gone, has no gossip or
        does not start ends in the failing line; before the wipe each stays a setup fault. A packet the realm refused
        is the stimulus's own fault, and writes none."""
        undone = self.method("Undone")
        self.assertRegex(undone, r"if \(start\.kind != S::Kind::Wipe \|\| !wiped\)\n\s*\{\n\s*Fail\(why\);\n\s*return;")
        self.assertIn('facts["second_attempt"] = why;', undone)
        self.assertIn("WipeLine(false);", undone)
        gossip = self.method("Gossip")
        for why in ("neptulon_missing", "neptulon_no_gossip", "neptulon_not_started"):
            self.assertIn(f'Undone("{why}");', gossip)
        self.assertNotIn("Fail(", gossip)
        wipe = self.method("Wipe")
        self.assertNotIn("Fail(", wipe)  # a wipe nobody failed goes on to the gossip wait, which reads it
        self.assertIn('facts["wipe_failed"] = failed;', wipe)
        self.assertIn('Phase("gossip_back");', wipe)

    def test_s1_reads_ozumat_before_the_second_start(self):
        """tott-9: read in the tick of the second start, just before its select; whatever of him is alive then is the
        wiped attempt's."""
        gossip = self.method("Gossip")
        read = gossip.index("leftOver = wiped && OzumatAlive(map);")
        self.assertLess(read, gossip.index("CMSG_GOSSIP_SELECT_OPTION"))
        phase_two = self.method("PhaseTwo")
        self.assertIn("S::PhaseTwoAgain(alive, phaseMs, leftOver)", phase_two)
        self.assertIn("S::GossipBackMs(wipedMs, gossipBackMs, elapsed), phase2, leftOver)", self.method("WipeLine"))

    def test_s2_s4_and_s6_write_the_failing_line_of_what_they_test(self):
        """Rule B: Ulthok gone before the pull, door 4 shut on the fourth sentry, a leader the elevator left below."""
        for name in ("Beside", "Engage"):
            with self.subTest(name=name):
                self.assertIn("if (!boss || !boss->IsAlive()) { NoBoss(); return; }", self.method(name))
        gone = self.method("NoBoss")
        self.assertRegex(gone, r"if \(start\.kind != S::Kind::Restart\)\n\s*\{\n"
                               r'\s*Fail\("boss_missing"\);\n\s*return;')
        self.assertIn("FormatRestartStim(summoned, false, forced)", gone)
        kill = self.method("SentriesKill")
        shut = kill.index("if (!open)")
        self.assertLess(shut, kill.index("FormatSentriesStim(false, LivingCorruptions(map))"))
        self.assertLess(kill.index("FormatSentriesStim("), kill.index('Fail("door4_not_opened");'))
        self.assertLess(kill.index('Fail("sentries_missing");'), shut)  # fewer than four: nothing was tested
        fire = self.method("Fire")
        self.assertLess(fire.index("S::ElevatorFailure(elevator.Members(), inBox)"), fire.index("CMSG_AREATRIGGER"))
        watch = self.method("Watch")
        self.assertNotIn("Fail(", watch)
        self.assertIn("bool const leaderLeft = !fixtureUp && phaseMs >= LeaderUpMs;", watch)
        self.assertIn("if (!leaderLeft && (!fixtureUp || !elevator.Done(elapsed)))", watch)

    def test_every_phase_from_his_start_to_the_kill_holds_it_first(self):
        """From Neptulon's start to the stimulus's own wipe or kill, each tick checks his encounter before it acts or
        times out; the wipe, his return and the cleanup never do."""
        for name, act, timeout in (("PhaseTwo", "Unit::Kill(ozumat, player);", "phaseMs < PhaseTwoMs"),
                                   ("Sappers", "Unit::Kill(player, sapper);", "phaseMs >= PhaseTwoMs"),
                                   ("PhaseThree", "clock.Engaged(elapsed);", "phaseMs >= PhaseThreeMs")):
            with self.subTest(name=name):
                body = self.method(name)
                self.assertEqual(body.count("StartHeld(player, map)"), 1)
                self.assertLess(body.index("StartHeld(player, map)"), body.index(act))
                self.assertLess(body.index("StartHeld(player, map)"), body.index(timeout))
        kill = self.method("Kill")
        self.assertRegex(kill, r"if \(start\.boss == Boss::Ozumat\)\n\s*\{\n\s*KeepWhole\(player, map\);\n"
                               r"\s*if \(!StartHeld\(player, map\)\)")  # inside Ozumat's block: other kills never
        self.assertEqual(kill.count("StartHeld(player, map)"), 1)
        self.assertLess(kill.index("StartHeld(player, map)"), kill.index("clock.KillDue(elapsed)"))
        self.assertLess(kill.index("StartHeld(player, map)"), kill.index("Unit::DealDamage(player, boss,"))
        for name in ("Wipe", "GossipBack", "Cleanup"):
            with self.subTest(name=name):
                self.assertNotIn("StartHeld(", self.method(name))

    def test_a_fixture_dead_before_the_pull_is_read_names_its_killer(self):
        """On 2026-12-30 S2's fixture waited 11.5 s for Ulthok without healing, and one dead beside him read as an
        Ulthok who answers nobody (G8). Each step asks first, before a boss that killed him and left reads as gone."""
        for name in ("UlthokWait", "Beside", "Engage"):
            with self.subTest(name=name):
                self.assertTrue(self.method(name).startswith("        if (FixtureLost(player))\n            return;\n"))
        for name in ("UlthokWait", "Engage"):
            with self.subTest(name=name):
                self.assertEqual(self.method(name).count("player->SetFullHealth();"), 1)
        lost = re.search(r"^    bool FixtureLost\(Player\* player\)\n    \{\n(.*?)^    \}$", self.native(), re.M | re.S)
        self.assertIsNotNone(lost, "one FixtureLost(player)")
        lost = lost.group(1)
        self.assertTrue(lost.startswith("        if (player->IsAlive())\n            return false;\n"))
        self.assertIn("if (start.kind == S::Kind::Restart && S::FightBegan(death))", lost)
        self.assertIn("Line(Dojo::Tott::FormatRestartStim(summoned, true, forced));", lost)
        # he can't kill the fixture without being there, even in the tick he first shows
        self.assertRegex(lost, r"S::FightBegan\(death\)\)\s+\{\s+summoned = true;")
        self.assertIn("Fail(S::FixtureDied(death));", lost)
        self.assertEqual(self.native().count("FormatRestartStim(summoned, true,"), 1)

    def test_the_killer_is_the_fixture_s_own_and_the_spell_his_last_blow_s(self):
        shared = RUNTIME / "DojoFixtureWatch.cpp"
        self.assertTrue(shared.is_file(), "no DojoFixtureWatch.cpp")
        text = shared.read_text(encoding="utf-8")
        watch = re.search(r"^class FixtureWatch : public UnitScript\n\{\n(.*?)^\};$", text, re.M | re.S)
        self.assertIsNotNone(watch, "one FixtureWatch")
        watch = watch.group(1)
        for hook in ("UNITHOOK_MODIFY_SPELL_DAMAGE_TAKEN", "UNITHOOK_MODIFY_PERIODIC_DAMAGE_AURAS_TICK",
                     "UNITHOOK_MODIFY_MELEE_DAMAGE", "UNITHOOK_ON_UNIT_DEATH"):
            self.assertIn(hook, watch)
        self.assertEqual(watch.count("Struck("), 3)
        self.assertIn("GetSummonerUnit()", text)
        self.assertIn("new FixtureWatch();", text)
        self.assertIn("Dojo::WatchFixture(player->GetGUID());", self.method("Login"))
        self.assertIn("Dojo::WatchFixture(ObjectGuid::Empty);", self.method("Cleanup"))
        raid = (RUNTIME / "DojoRaid.cpp").read_text(encoding="utf-8")
        self.assertEqual(raid.count("AddSC_dojo_fixture_watch();"), 1)

    def test_a_blow_that_landed_with_no_release_after_is_a_lost_release(self):
        """Erunak's late first Reset clears the release his blow set: erunak_release_lost only when that is what the
        tick shows (Ghur'sha there and still unselectable, Erunak alive and not evading, the blow at his floor), never
        from time alone: the wait counts world ticks as well as ReleaseWaitMs, and a dead fixture fails at once."""
        erunak = self.method("Erunak")
        self.assertLess(erunak.index("if (First())"), erunak.index("blowLanded = false;"))  # each attempt's own blow
        blow = erunak.index("Unit::DealDamage(player, erunak,")
        self.assertIn("blowLanded = erunak->IsAlive() && L::ErunakReleased(", erunak[blow:])
        let_go = self.method("LetGo")
        self.assertTrue(let_go.startswith('        if (!player->IsAlive()) { Fail("fixture_died"); return; }\n'))
        self.assertRegex(let_go, r"if \(First\(\)\)\n\s*releaseTicks = 0;\n\s*\+\+releaseTicks;")
        wait = let_go.index("if (!S::ReleaseGivenUp(phaseMs, releaseTicks))")
        self.assertLess(let_go.index("++releaseTicks;"), wait)
        for field in ("moment.ghurshaPresent = ghursha != nullptr;",
                      "moment.ghurshaUnselectable = ghursha && ghursha->HasUnitFlag(UNIT_FLAG_NOT_SELECTABLE);",
                      "moment.erunakAlive = erunak && erunak->IsAlive();",
                      "moment.erunakEvading = erunak && erunak->IsInEvadeMode();",
                      "moment.blowLanded = blowLanded;"):
            with self.subTest(field=field):
                self.assertLess(wait, let_go.index(field))
                self.assertLess(let_go.index(field), let_go.index("Fail(S::ReleaseFailure(moment));"))
        self.assertIn("Spawned(map, Table().erunak.front().first)", let_go)  # a look, never a grid load
        for literal in ('Fail("ghursha_not_released")', 'Fail("erunak_release_lost")', "ReleaseMs"):
            self.assertNotIn(literal, self.native().replace("ReleaseWaitMs", ""))

    def test_s6_s_cleanup_logs_out_every_member_online_each_tick_from_home(self):
        """A login still in flight when S6 aborts lands later: each tick sends home, unbinds and logs out whoever of
        the party is online, until the party's login window has passed with nobody online."""
        body = self.method("Logout")
        self.assertIn("S::PartyLogoutState(", body)
        self.assertIn("S::PartyStepOf(", body)
        self.assertIn("Dojo::LogoutRaidFixture(", body)
        self.assertLess(body.index("TeleportTo(0,"), body.index("Dojo::LogoutRaidFixture("))
        self.assertLess(body.index("PlayerUnbindInstance("), body.index("Dojo::LogoutRaidFixture("))
        self.assertNotIn("Dojo::LogoutRaidFixture(", self.method("Cleanup"))

    def test_s3_reads_ozumat_s_blights_as_hazards_and_kills_his_sappers_once_his_blight_is_on(self):
        hazards = re.search(r"^std::vector<S::Pool> Hazards\(Player\* \w+\)\n\{\n(.*?)^\}$", self.native(),
                            re.M | re.S)
        self.assertIsNotNone(hazards, "one Hazards(player)")
        for word in ("L::NPC_BLIGHT_OF_OZUMAT,", "L::NPC_BLIGHT_OF_OZUMAT_2"):
            self.assertIn(word, self.native())
        self.assertIn("Blights", hazards.group(1))
        sappers = self.method("Sappers")
        self.assertIn("S::SappersDue(", sappers)
        for word in ('facts["sappers_due_by"]', 'facts["sappers_wait_ms"]', "S::SappersCallName("):
            self.assertIn(word, sappers)
        kill = self.method("Kill")
        self.assertLess(kill.index('facts["blights_at_kill"]'), kill.index("Unit::DealDamage("))
        self.assertIn('facts["blights_at_count"]', self.method("Sample"))

    def test_s3_halves_a_sapper_s_health_and_ozumat_s_and_reads_each_before_it_dies(self):
        """The reading is written as it is made, so a kill that comes late or a setup fault after it cannot lose it. A
        unit gone before its reading is a setup fault: nothing was read."""
        read = self.method("ReadRegen")
        self.assertLess(read.index("unit->SetHealth("), read.index("S::RegenReadMs"))
        self.assertLess(read.index("S::RegenReadMs"), read.index("Line(Dojo::Tott::FormatRegen("))
        for word in ("DealDamage", "Unit::Kill", "SetInCombatWith", "SetRegeneratingHealth", "AddAura", "CastSpell"):
            self.assertNotIn(word, read)  # the unit is left as the script made it
        sappers = self.method("Sappers")
        self.assertIn('Fail("regen_unit_lost")', sappers)
        self.assertLess(sappers.index("ReadRegen("), sappers.index("Unit::Kill(player, sapper);"))
        self.assertIn("RegenUnit::Sapper", sappers)
        kill = self.method("Kill")
        self.assertLess(kill.index("ReadRegen("), kill.index("clock.KillDue(elapsed)"))
        self.assertIn("RegenUnit::Ozumat", kill)

    def test_s3_s_exit_leaves_a_room_wide_pulse_to_the_count(self):
        """Nothing can be left from a pulse that covers the room (44834's 83608): the exit leaves it out and still
        leaves the 10 yd ones, and the count, which leaves nothing out, fails on its aura if it still pulses."""
        leave = self.method("LeaveHazards")
        for word in ("S::ExitPools(", "S::ExitRings(", 'facts["exit_pools_at_kill"]'):
            self.assertIn(word, leave)
        self.assertNotIn("reach +=", leave)
        self.assertNotIn("ExitPools", self.method("Sample"))
        kill = self.method("Kill")
        self.assertLess(kill.index("Unit::DealDamage("), kill.index('facts["blights_after_blow"]'))
        self.assertLess(kill.index('facts["blights_after_blow"]'), kill.index("LeaveHazards("))
        self.assertIn('facts["blight_pulses_missing"]', kill)
        text = self.native()
        self.assertIn("std::optional<float> PulseRadius(uint32 spell)", text)
        self.assertIn("if (std::optional<float> const radius = PulseRadius(pulse))", text)

    def test_the_way_in_is_the_portal_s_own_trigger(self):
        text = self.native()
        self.assertNotIn("GetMapEntranceTrigger", text)
        self.assertIn("EntranceTrigger = 6201;", text)
        self.assertIn("GetAreaTriggerTeleport(EntranceTrigger)", self.method("Login"))

    def test_s2_outside_ulthok_s_trigger_is_a_setup_fault(self):
        body = self.method("UlthokTriggerTaken")
        check = "if (std::string_view why = S::UlthokTriggerFailure(inTrigger); !why.empty()) { Fail(why); return; }"
        self.assertLess(body.index(check), body.index("Send("))

    def test_s1_s_clock_starts_at_the_fixture_s_death(self):
        phase_two = self.method("PhaseTwo")
        self.assertLess(phase_two.index("Unit::Kill(ozumat, player);"), phase_two.index("wipedMs = elapsed;"))
        self.assertNotIn("wipedMs =", self.method("Wipe"))
        self.assertIn('facts["wipe_fail_ms"]', self.method("Wipe"))

    def test_s6_s_rows_carry_each_teleport_s_raw_yards(self):
        body = self.method("Watch")
        for word in ('"to_target_yd"', '"to_leader_yd"'):
            self.assertIn(word, body)
        self.assertIn("sPlayerbotAIConfig.FollowDistance <= S::TargetYards", self.native())
        self.assertIn('"follow_distance_within_target"', self.native())

    def test_s6_s_receipt_says_what_each_member_was_doing(self):
        """One member needs about 28 s for the elevator. Read at the trigger and again once the leader is up: a bot
        that drinks sits, and its AI waits as long as the drink takes. For the report only; no line carries it."""
        doing = self.method("Doing")
        for word in ('"health_pct"', "GetHealthPct()", '"mana_pct"', "GetPowerPct(POWER_MANA)", '"sitting"',
                     "IsSitState()", '"long_wait"', "!ai->IsActive()", '"last_action"',
                     "LastExecuted(engine->GetLastAction())"):
            self.assertIn(word, doing)
        self.assertIn("GetMaxPower(POWER_MANA) ?", doing)
        fire, watch = self.method("Fire"), self.method("Watch")
        self.assertLess(fire.index("Doing(bot)"), fire.index('facts["party_at_trigger"]'))
        self.assertLess(fire.index('facts["party_at_trigger"]'), fire.index("Send("))
        self.assertLess(watch.index('!facts.contains("party_leader_up")'), watch.index("elevator.LeaderUp(elapsed)"))

    def test_s6_s_receipt_names_what_the_replay_changed(self):
        """The socketless fixture gets the PlayerbotMgr a socketed login gets (Playerbots.cpp:159), only under a
        config that makes it no bot and logs no bots in with it, and the mgr is proved gone after its logout."""
        text = self.native()
        self.assertRegex(text, r"PlayerbotsMgr::instance\(\)\.AddPlayerbotData\(\w+, false\)")
        for word in ("fixture_playerbot_mgr_added", "antidos_skipped", "fixture_playerbot_mgr_unsafe",
                     "fixture_playerbot_mgr_gone", "Playerbots.cpp:159"):
            self.assertIn(word, text)


class CliTest(unittest.TestCase):
    def test_realm_tott_stim_runs_the_stimuli_and_exits_on_their_verdict(self):
        from leeroy_dojo import __main__ as entry
        from test_realm import Synthetic
        synthetic = Synthetic()
        self.addCleanup(synthetic.close)
        layout_path = synthetic.write()
        for ok, code in ((True, 0), (False, 1)):
            with self.subTest(ok=ok), patch.object(tott_stim, "run", return_value={"ok": ok, "out": "x"}) as run:
                self.assertEqual(entry.main(["realm", "--layout", str(layout_path), "tott-stim"]), code)
                self.assertEqual(run.call_count, 1)
        with patch.object(tott_stim, "run", side_effect=LayoutError("mod-leeroy on")):
            self.assertEqual(entry.main(["realm", "--layout", str(layout_path), "tott-stim"]), 1)



class DeadlineTest(unittest.TestCase):
    def test_every_stimulus_keeps_the_table_s_one_deadline(self):
        self.assertEqual(tott_stim.DUNGEON.deadlines, ())
        for session in tott_stim.DUNGEON.sessions:
            for name, arg in session:
                self.assertEqual(stim.deadline_s(tott_stim.DUNGEON, name, arg), tott_stim.DUNGEON.deadline_s)

if __name__ == "__main__":
    unittest.main()
