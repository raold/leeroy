"""python -m leeroy_dojo realm --layout <layout.json> <command>: the dojo's training realm."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import mysql, provision, world
from .layout import LayoutError, load
from .ra import RaError


class SeedCounts(argparse.Action):
    """`--seeds SET=N`, once a set: the run takes each named set's first N seeds, and is partial."""

    def __call__(self, parser, namespace, value, option_string=None):
        name, sep, count = value.partition("=")
        if name not in ("A", "B", "S5") or not sep or not count.isdigit():
            parser.error(f"{option_string} takes SET=N, SET one of A, B, S5: not {value!r}")
        counts = dict(getattr(namespace, self.dest) or {})
        if name in counts:
            parser.error(f"{option_string} names set {name} twice")
        counts[name] = int(count)
        setattr(namespace, self.dest, counts)


def add_parser(sub) -> None:
    realm = sub.add_parser("realm", help="provision and run the dojo's disposable training realm")
    realm.add_argument("--layout", required=True, help="the dojo layout file")
    cmds = realm.add_subparsers(dest="realm_command", required=True)
    cmds.add_parser("db-init", help="create the dojo MySQL instance: my.ini, credentials, a fresh data folder")
    cmds.add_parser("db-start", help="start the dojo MySQL instance (a plain hidden process)")
    cmds.add_parser("db-stop", help="shut the dojo MySQL instance down cleanly")
    cmds.add_parser("db-status", help="report whether the dojo MySQL instance runs and is the dojo's")
    cmds.add_parser("db-check", help="check the instance's identity, schema set and the restricted user's grants")
    raids = cmds.add_parser("raid-acceptance", help="run real raid mechanics in a dedicated stopped dojo realm")
    raids.add_argument("--scenario", action="append", choices=("valithria", "twins", "poison", "lk-terenas", "lk-defile"),
                       help="repeat to select gates; defaults to Valithria, Twins and Living Poison")
    offline = cmds.add_parser("offline-acceptance", help="prepare a synthetic guild and observe a real offline raid job")
    offline.add_argument("--target", required=True, choices=("toc-beasts", "toc-full", "toc-full-anub-wipe", "ulduar-full", "ulduar-route", "toc-slime-pools", "toc-slime-pools-control",
        "ulduar-xt", "ulduar-restart", "ulduar-tank-restart", "ulduar-forced-tank-restart",
        "icc-deathwhisper", "icc-gunship", "icc-valithria", "icc-valithria-frontier", "offline-reserves",
        "naxx-gothik-pass", "naxx-gothik-pass-control", "toc-anub-intro", "toc-anub-pass", "offline-native-stall",
        "icc-saurfang-intro", "icc-saurfang-intro-control", "icc-anchor-fall", "icc-anchor-fall-dead"))
    offline.add_argument("--toc-worm-support", action="store_true", help="measure the candidate worm support in this isolated run")
    offline.add_argument("--profile", action="store_true", help="capture isolated native bot timings without changing verdict limits")
    cmds.add_parser("lead-acceptance", help="observe native open-world leading, following, waiting and restoration")
    beside_cases = cmds.add_parser("beside", help="the cases for a dead bot raised beside its owner, mod-leeroy on")
    beside_cases.add_argument("--case", action="append", choices=("5", "1a", "1b", "2", "3", "4"),
                              help="repeat to select cases; defaults to all, case 5 first")
    cmds.add_parser("found", help="the level 90 foundation's in-world stimuli (F4, F6-F10) under brc-foundation-stim")
    cmds.add_parser("brc-stim", help="the Blackrock Caverns gate's in-world stimuli (S1-S4: G8, G9, C8), mod-leeroy off")
    cmds.add_parser("tott-stim",
                    help="the Throne of the Tides gate's stimuli (S1-S4, S6: G8, G9, G11, C3-S4), mod-leeroy off")
    tott_diag = cmds.add_parser("tott-diag", help="the R8 capture under the tott-r8-trace overlay: diagnostic only, "
                                "no gate (each bot's targeting while Ghur'sha holds a member; Naz'jar's fight)")
    tott_diag.add_argument("cases", nargs="+", choices=("ghursha", "nazjar", "nazjar-held"),
                           help="run in one boot, in order; nazjar-held is the ruled re-run of nazjar")
    cmds.add_parser("tjs-stim", help="the Temple of the Jade Serpent gate's stimuli (S1-S7: G7-S7, G7-S5, G8, G9, "
                    "G11, C1-S2, C2-S2, C4-S5, C8-S5, C1-S4), mod-leeroy off")
    cmds.add_parser("sc-stim", help="the Stonecore gate's stimuli (S1-S4, S6-S9: G8, G9, G11, C2b, C5b, C7, "
                    "C9-S9, C9-S8), mod-leeroy off")
    from .sets import MODES, TABLES
    dungeon_sets = cmds.add_parser("sets", help="a dungeon gate's sets (A, B, S5) as one-run .dc test plans by seed, "
                                   "under the dungeon-gate overlay, judged once every set is done")
    dungeon_sets.add_argument("--dungeon", required=True, choices=sorted(TABLES))
    dungeon_sets.add_argument("--only", action="append", choices=("A", "B", "S5"), help="run only these sets")
    dungeon_sets.add_argument("--resume", type=Path, help="go on with the run in this directory")
    dungeon_sets.add_argument("--reason", help="with --resume, after a world that ended by itself or hung: why it did, "
                                               "in a person's words; the report keeps it")
    once = dungeon_sets.add_mutually_exclusive_group()
    once.add_argument("--judge", type=Path, help="judge the run in this directory again; runs nothing")
    dungeon_sets.add_argument("--shown-by", type=Path, action="append", metavar="DIR", help="with --judge: a folder of "
                              "control runs or of the rounds on the same build, whose lines may show that a counter "
                              "behind a \"never\" bar counts (repeatable)")
    once.add_argument("--seeds", action=SeedCounts, metavar="SET=N",
                      help="run only these sets, each its first N seeds (repeat per set); the run is partial and no "
                           "gate gives it a verdict")
    once.add_argument("--mode", choices=MODES,
                      help="read (the default) runs everything; proof starts no run once a set's clear bar is out of "
                           "reach. A resume keeps the run's mode")
    full = cmds.add_parser("full-run", help="one run of a dungeon from its entrance to its end, for a person to read: "
                           "bosses, deaths, time and where it stopped; never a gate",
                           epilog="It needs no stimuli and forces nothing. Ctrl+C stops the world and writes the report.")
    full.add_argument("--dungeon", required=True, choices=sorted(TABLES))
    full.add_argument("--seed", required=True, type=int, help="its party's; one that no registered plan has")
    from .brc_diag import FOLLOW_AT, NAMES as DIAG_PARTS
    diag = cmds.add_parser("diag", help="the Blackrock Caverns diagnosis: a few tries at each boss, some from later "
                           "starts, and the follower check; never a gate",
                           epilog="Ctrl+C stops the world and writes the report. A runner that is killed leaves its "
                           "world running: `realm world-stop` ends it, then --resume goes on.")
    diag.add_argument("--only", action="append", choices=DIAG_PARTS, help="run only these parts now")
    folder = diag.add_mutually_exclusive_group()
    folder.add_argument("--resume", type=Path, help="go on with the diagnosis in this directory")
    diag.add_argument("--reason", help="with --resume, after a world that ended by itself or hung: why it did, in a "
                                       "person's words; the report keeps it")
    folder.add_argument("--report", type=Path, help="write the report of the diagnosis in this directory again, with "
                        "the rulings in its rulings.json; starts nothing")
    diag.add_argument("--follow", nargs=4, type=float, metavar=("X", "Y", "Z", "PAST_X"),
                      help="another spot for the follower check than the registered "
                      + " ".join(f"{v:g}" for v in FOLLOW_AT) + ", and the x past the landing")
    diag.add_argument("--follow-again", action="store_true", help="with --resume: run the follower check once more, "
                      "where its only run read \"no data\"; a pass or a fail is final")
    diag.add_argument("--at-once", type=int, default=1, metavar="N", help="parties at once; only 1 is accepted")
    from .patrolrez_run import CASES as PATROL_CASES
    patrol = cmds.add_parser("patrolrez", help="a death beside Rom'ogg's round: the hold, the raises and the regroup of "
                             "dungeon-clear 0048, one case per run")
    patrol.add_argument("--only", action="append", choices=PATROL_CASES, help="run only these cases")
    patrol.add_argument("--go-on", metavar="REASON", help="go on after a crash or another stop for a person: what was "
                        "found; the report prints it")
    from .brc_rounds import NAMES as ROUNDS, PLANS as ROUND_PLANS
    rounds = cmds.add_parser("brc-rounds", help="the registered rounds on a new Blackrock Caverns build, before its "
                             "sets: which seeds, and when each ends, is one table in the code",
                             epilog="One call starts one world. Whatever took it down, going on needs --resume and "
                             "--reason. Ctrl+C stops the world and writes the report.")
    rounds.add_argument("--plan", choices=tuple(ROUND_PLANS), help="which table of rounds a new start plays; --resume "
                        "takes it from the folder")
    rounds.add_argument("--only", action="append", choices=ROUNDS, help="play only these rounds of the plan now")
    folder = rounds.add_mutually_exclusive_group()
    folder.add_argument("--resume", type=Path, help="go on with the rounds in this directory; needs --reason")
    rounds.add_argument("--reason", help="why this call goes on, or why it plays seeds again that the same build has "
                        "played under another configuration, in a person's words; the report keeps it")
    folder.add_argument("--report", type=Path, help="write the report of the rounds in this directory again, with the "
                        "rulings in its rulings.json; starts nothing")
    from .brc_control import NAMES as CONTROLS
    control = cmds.add_parser("brc-control", help="Blackrock Caverns' control runs: a world with two settings off, in "
                              "which the counters behind three \"never\" bars rise on purpose; no win, no loss, no bar",
                              epilog="One call starts one world. Whatever took it down, going on needs --resume and "
                              "--reason. Ctrl+C stops the world and writes the report.")
    control.add_argument("--only", action="append", choices=CONTROLS, help="play only these control runs now")
    folder = control.add_mutually_exclusive_group()
    folder.add_argument("--resume", type=Path, help="go on with the control runs in this directory; needs --reason")
    control.add_argument("--reason", help="why this call goes on, or why it plays seeds again that these commits have "
                         "played under another configuration, in a person's words; the report keeps it")
    folder.add_argument("--report", type=Path, help="write the report of this directory again; starts nothing")
    from .brc_live import READINGS
    live = cmds.add_parser("brc-live", help="the registered readings between Blackrock Caverns' sets and its release: "
                           "with a person in the group, and with live's settings; never a gate",
                           epilog="Each reading has a realm overlay of its own, so one call plays one. Ctrl+C stops the "
                           "world and writes the report.")
    live.add_argument("reading", choices=tuple(READINGS))
    folder = live.add_mutually_exclusive_group()
    folder.add_argument("--resume", type=Path, help="go on with the reading in this directory; needs --reason")
    live.add_argument("--reason", help="why this call goes on, in a person's words; the report keeps it")
    folder.add_argument("--report", type=Path, help="write the report of this directory again; starts nothing")
    vehicles = cmds.add_parser("vehicle-acceptance", help="observe real raid vehicle boarding, movement and combat")
    vehicles.add_argument("--scenario", action="append", choices=("leviathan", "leviathan-reset", "malygos"))
    sota = cmds.add_parser("sota-acceptance", help="Strand of the Ancients bots in a real battleground: matches, the "
                           "no-strand and switch-off controls, the led match, the 15v15 Arathi Basin cost baseline and the "
                           "coordinate path probe")
    sota.add_argument("--size", type=int, choices=(7, 15), default=15, help="players a side (default 15)")
    sota.add_argument("--matches", type=int, default=3, help="positive matches, 0-10 (default 3)")
    sota.add_argument("--no-negative", action="store_true", help="skip the no-strand control match")
    sota.add_argument("--no-switch-control", action="store_true",
                      help="skip the Playerbots.SotaTactics = 0 control match")
    sota.add_argument("--no-led", action="store_true", help="skip the led match (Dojomaster leads one fixture)")
    sota.add_argument("--no-ab-baseline", action="store_true", help="skip the 15v15 Arathi Basin cost baseline")
    sota.add_argument("--probe", action="store_true", help="first probe every planner route on the navmesh")
    yogg = cmds.add_parser("yogg-acceptance", help="observe one real Yogg brain-team wave and its actual illusion")
    yogg.add_argument("--profile", action="store_true", help="capture isolated native bot timings without changing verdict limits")
    poison = cmds.add_parser("poison-acceptance",
                             help="a dungeon-clear-led party in Naxxramas' Living Poison hall: crossing, resting or a rez in its lanes")
    poison.add_argument("--case", required=True,
                        choices=("cross", "rest", "rez", "rez-dc", "rez-solo", "clouds", "follow", "lead-cross"))
    poison.add_argument("--runs", type=int, default=3, help="consecutive runs of the case (default 3); it passes only if all pass, and fewer than 3 is a sample, never a pass")
    poison.add_argument("--baseline", action="store_true",
                        help="lead-cross only, on a build without the fix: the red receipt, passed only if every run "
                             "met the ledge's hold and failed on it (one run is enough)")
    humanizer = cmds.add_parser("humanizer-ab",
                                help="paired runs of a case with mod-leeroy's humanizer off (measuring) and on, judged "
                                     "against its kill and success criteria")
    humanizer.add_argument("--case", required=True,
                           choices=("toc-slime-pools", "poison-cross", "poison-clouds", "poison-follow"))
    humanizer.add_argument("--pairs", type=int, default=3,
                           help="control/treatment pairs (default 3); fewer than 3 is a sample, never a receipt")
    humanizer.add_argument("--flip", choices=("enable", "profiles"), default="enable",
                           help="what the sides differ in: the humanizer itself (default), or its skill profiles with "
                                "the humanizer on both sides (judged on the spread between members; use 5 pairs)")
    deathwhisper = cmds.add_parser("deathwhisper-ab",
                                   help="#606's Deathwhisper A/B: icc-deathwhisper with Leeroy.Mechanics.Spacing and "
                                        "StopCasts 0 against 1, judged per phase on Death and Decay hits")
    runs = deathwhisper.add_mutually_exclusive_group(required=True)
    runs.add_argument("--pairs", type=int,
                      help="run this many alternating control/treatment pairs (4 or more; fewer is not_exercised)")
    runs.add_argument("--receipts", nargs="+", type=Path,
                      help="judge these offline-acceptance --target icc-deathwhisper run folders, in run order, two "
                           "to a pair")
    from .campaign import GATES
    campaign = cmds.add_parser("gate-campaign", help="require consecutive complete gate pairs on one candidate")
    campaign.add_argument("--gate", required=True, choices=tuple(GATES))
    campaign.add_argument("--runs", type=int, default=3, help="3-100 consecutive pairs; any failure stops the campaign")
    pb = cmds.add_parser("pb-acceptance",
                         help="run upstream's playerbots integration-test harness headless on the stopped dojo world")
    pb.add_argument("--scenario", action="append", dest="scenarios",
                    help="a scenario, a prefix of several, name*N for a bench or all (repeatable, or space or comma "
                         "separated); default self_test, bot_smoke and ready_check")
    pb.add_argument("--timeout", type=int, default=3600,
                    help="seconds before the worldserver is killed and the run fails (default 3600; the first boot "
                         "builds the bot pool)")
    pb.add_argument("--fresh-db", action="store_true",
                    help="drop and recreate the three harness schemas first (the next boot rebuilds the bot pool)")
    pb.add_argument("--prepare-only", action="store_true",
                    help="create the harness schemas and write test_env, then stop")
    vt = cmds.add_parser("valithria-encounter",
                         help="full Valithria pulls of a fixed ten-player bot raid, healer focus off and on")
    vt.add_argument("--run", action="append", dest="runs",
                    help="difficulty:mode, 10n or 10h with before, after, noportals, adds or turns (repeatable; "
                         "default the four after/turns runs)")
    vt.add_argument("--item-level", type=int, default=245,
                    help="epic gear cap for the fixtures (default 245; the guild's raiders average 238)")
    vt.add_argument("--owner-buffs", action="store_true",
                    help="give the fire-mage leader the owner's auras (haste, spell power, crit); a separate variant")
    acc_run = cmds.add_parser("acceptance", help="open the training arena, verify both actors, close it, compare")
    acc_run.add_argument("--scenario", type=Path, required=True)
    acc_run.add_argument("--keep-running", action="store_true", help="leave a worldserver this command started")
    ctl = cmds.add_parser("control-acceptance",
                          help="exclusive control and ordinary execution in the training arena, then shutdown while owned")
    ctl.add_argument("--scenario", type=Path, required=True)
    rst = cmds.add_parser("reset-acceptance",
                          help="consecutive episode resets from every condition, against a restart-based reference")
    rst.add_argument("--scenario", type=Path, required=True)
    rst.add_argument("--resets", type=int, default=100, help="how many resets (default 100)")
    rst.add_argument("--cases", help="a comma-separated trial list of conditions instead of the schedule")
    g1 = cmds.add_parser("g1", help="scripted diagnostic episodes through the endpoint, the stock baseline and the G1 report")
    g1.add_argument("--scenario", type=Path, required=True)
    g1.add_argument("--quick", action="store_true", help="one episode of each kind instead of the whole plan")
    g1.add_argument("--reset-run", type=Path, help="the reset-acceptance run to cite (default: the latest)")
    g1.add_argument("--control-run", type=Path, help="the control-acceptance run to cite (default: the latest)")
    prov = cmds.add_parser("provision", help="stage the dojo build's binaries and write the training configs")
    prov.add_argument("--scenario", type=Path, help="scenario manifest the worldserver loads (pins its hash)")
    prov.add_argument("--configs-only", action="store_true", help="rewrite the configs, keep the staged binaries")
    prov.add_argument("--only", action="append", help="write only this config (repeatable), e.g. worldserver.conf")
    cmds.add_parser("schema-build", help="build or update the dojo schemas with the core's auto-setup (dry run)")
    load_sql = cmds.add_parser("sql-load", help="load one .sql file into a dojo schema as the restricted dojo user")
    load_sql.add_argument("--file", type=Path, required=True)
    load_sql.add_argument("--schema", default="world", help="the dojo schema kind: world (default), characters, auth "
                          "or playerbots")
    acc = cmds.add_parser("accounts", help="create the RA admin and the fixture account; point realm 1 at the dojo")
    acc.add_argument("--fixture-account", default="DOJOFIXTURE")
    cmds.add_parser("world-start", help="start the dojo worldserver (preflight first) and wait for RA")
    cmds.add_parser("world-stop", help="shut the dojo worldserver down through RA")
    cmds.add_parser("world-status", help="report whether the dojo worldserver runs")
    ra_cmd = cmds.add_parser("ra", help="run one console command on the dojo worldserver")
    ra_cmd.add_argument("text", nargs="+")


def run(args: argparse.Namespace) -> int:
    try:
        layout = load(args.layout)
    except LayoutError as e:
        print(f"realm: {e}", file=sys.stderr)
        return 2
    command = args.realm_command
    try:
        if command == "db-init":
            mysql.init(layout)
        elif command == "db-start":
            ident = mysql.start(layout)
            print(f"dojo mysql: {ident['version']} on 127.0.0.1:{ident['port']}, datadir {ident['datadir']}")
        elif command == "db-stop":
            mysql.stop(layout)
        elif command == "db-status":
            print(json.dumps(mysql.status(layout), indent=2))
        elif command == "db-check":
            from .checks import db_check
            report = db_check(layout)
            for c in report["checks"]:
                print(f"{c['status']:<4} {c['check']}: {c['detail']}")
            return 0 if report["ok"] else 1
        elif command == "acceptance":
            from ..scenario import load_manifest
            from .acceptance import run as run_acceptance
            report = run_acceptance(layout, load_manifest(args.scenario).data, stop_after=not args.keep_running)
            arena = report.get("arena") or {}
            print(f"open: {report['open_result']}")
            print(f"close: {report['close_result']}")
            print(f"identical loadouts: {arena.get('identical')}; arena problems: {arena.get('problems')}")
            print(f"progression side effects: {report['side_effects']['progression'] or 'none'}")
            print(f"bookkeeping changes: {report['side_effects']['bookkeeping'] or 'none'}")
            print(f"live untouched: {report['live_untouched']}; worker peers {report['worker_peers_open']}")
            print(f"acceptance: {'ok' if report['ok'] else 'FAILED'} ({report['out']})")
            return 0 if report["ok"] else 1
        elif command == "control-acceptance":
            from ..scenario import load_manifest
            from .control import ControlError, run as run_control
            try:
                report = run_control(layout, load_manifest(args.scenario).data)
            except ControlError as e:
                print(f"realm control-acceptance: {e}", file=sys.stderr)
                return 1
            for case in report["cases"]:
                print(f"{'ok  ' if case['ok'] else 'FAIL'} {case['case']}")
            print(f"control acceptance: {'ok' if report['ok'] else 'FAILED'} ({report['out']})")
            return 0 if report["ok"] else 1
        elif command == "reset-acceptance":
            from ..scenario import load_manifest
            from .control import ControlError
            from .reset import ResetError, run as run_resets
            if not 1 <= args.resets <= 1000:
                print("realm reset-acceptance: --resets must be 1-1000", file=sys.stderr)
                return 2
            try:
                report = run_resets(layout, load_manifest(args.scenario).data, resets=args.resets,
                                    cases=args.cases.split(",") if args.cases else None)
            except (ControlError, ResetError) as e:
                print(f"realm reset-acceptance: {e}", file=sys.stderr)
                return 1
            for check in report["checks"]:
                print(f"{'ok  ' if check['ok'] else 'FAIL'} {check['check']}")
            print(f"summary: {json.dumps(report['summary'])}")
            print(f"reset acceptance: {'ok' if report['ok'] else 'FAILED'} ({report['out']})")
            return 0 if report["ok"] else 1
        elif command == "g1":
            from ..client import DojoError
            from ..scenario import load_manifest
            from .control import ControlError
            from .g1 import G1Error, run as run_g1
            try:
                report = run_g1(layout, load_manifest(args.scenario).data, quick=args.quick, reset_run=args.reset_run,
                                control_run=args.control_run)
            except (ControlError, G1Error, DojoError) as e:
                print(f"realm g1: {e}", file=sys.stderr)
                return 1
            for check in report["checks"]:
                print(f"{'ok  ' if check['ok'] else 'FAIL'} {check['check']}")
            print(f"G1: {'passed' if report['ok'] else 'NOT passed'} ({report['out']})")
            return 0 if report["ok"] else 1
        elif command == "raid-acceptance":
            from .raids import SCENARIOS, run as run_raids
            report = run_raids(layout, scenarios=tuple(args.scenario) if args.scenario else SCENARIOS)
            print(f"Raid acceptance: {'passed' if report['ok'] else 'NOT passed'} ({report['out']})")
            return 0 if report["ok"] else 1
        elif command == "offline-acceptance":
            from .offline import run as run_offline
            report = run_offline(layout, target=args.target, toc_worm_support=args.toc_worm_support, profile=args.profile)
            print(f"Offline acceptance: {'passed' if report['ok'] else 'NOT passed'} ({report['out']})")
            from .offline_anchor import summary as anchor_summary
            if line := anchor_summary(report):
                print(f"     {line}")
            return 0 if report["ok"] else 1
        elif command == "lead-acceptance":
            from .lead import run as run_lead
            report = run_lead(layout)
            print(f"Lead acceptance: {'passed' if report['ok'] else 'NOT passed'} ({report['out']})")
            return 0 if report["ok"] else 1
        elif command == "beside":
            from . import beside
            report = beside.run(layout, [case for case in beside.ORDER if not args.case or case in args.case])
            print(f"Raise beside the owner: {'passed' if report['ok'] else 'NOT passed'} ({report['out']})")
            for played in report["runs"]:
                print(f"     {played['case']}.{played['number']}: {played['verdict']} ({played['why'] or 'as written'})")
            if report["stopped"]:
                print(f"     {report['stopped']}")
            return 0 if report["ok"] else 1
        elif command == "found":
            from . import found_run
            report = found_run.run(layout)
            print(f"Foundation stimuli: {'passed' if report['ok'] else 'NOT passed'} ({report['out']})")
            for gate in report.get("gates", []):
                print(f"     {gate['name']}: {gate['verdict']} ({gate['detail']})")
            return 0 if report["ok"] else 1
        elif command == "brc-stim":
            from . import brc_stim
            report = brc_stim.run(layout)
            print(f"BRC stimuli: {'passed' if report['ok'] else 'NOT passed'} ({report['out']})")
            for gate in report.get("gates", []):
                print(f"     {gate['name']}: {gate['verdict']} ({gate['detail']})")
            return 0 if report["ok"] else 1
        elif command == "tott-stim":
            from . import tott_stim
            report = tott_stim.run(layout)
            print(f"ToT stimuli: {'passed' if report['ok'] else 'NOT passed'} ({report['out']})")
            for gate in report.get("gates", []):
                print(f"     {gate['name']}: {gate['verdict']} ({gate['detail']})")
            return 0 if report["ok"] else 1
        elif command == "tott-diag":
            from . import tott_diag
            report = tott_diag.run(layout, cases=tuple(args.cases))
            print(f"ToT R8 capture: {'ran clean' if report['ok'] else 'NOT clean'} ({report['out']})")
            for case, found in (report.get("readings") or {}).items():
                print(f"  {case} reading: {found.get('reading', 'none')}")
                for w in found.get("windows", []):
                    # A hold too short to sample has no sampled span, only its own length (review r2's N2).
                    span = f"{w['from_ms']}-{w['to_ms']} ms" if "from_ms" in w else f"held {w['held_ms']} ms, unsampled"
                    print(f"     {span}, enslaved {w['enslaved']}: {w['reading']}")
                    if a := w.get("after"):
                        state = "alive" if a["alive"] else "dead"
                        print(f"       {a['ms']} ms on: {state}, lowest {a['low_hp']:.2f}%, lost {a['lost']}, "
                              f"{a['party']} of it by the party")
                if "after" in found:
                    print(f"     after a release: {found['after']}")
                for s in found.get("shields", []):
                    print(f"     shield {s['shield']}: {s['reading']}")
                for note in found.get("notes", []):
                    print(f"     note: {note}")
                if found.get("rerun_allowed"):
                    print("     one re-run allowed (realm tott-diag nazjar-held)")
            return 0 if report["ok"] else 1
        elif command == "tjs-stim":
            from . import tjs_stim
            report = tjs_stim.run(layout)
            print(f"TJS stimuli: {'passed' if report['ok'] else 'NOT passed'} ({report['out']})")
            for gate in report.get("gates", []):
                print(f"     {gate['name']}: {gate['verdict']} ({gate['detail']})")
            return 0 if report["ok"] else 1
        elif command == "sc-stim":
            from . import stonecore_stim
            report = stonecore_stim.run(layout)
            print(f"Stonecore stimuli: {'passed' if report['ok'] else 'NOT passed'} ({report['out']})")
            for gate in report.get("gates", []):
                print(f"     {gate['name']}: {gate['verdict']} ({gate['detail']})")
            for reading in stonecore_stim.readings(report):
                print(f"     {reading}")
            return 0 if report["ok"] else 1
        elif command == "sets":
            from . import sets
            table = sets.TABLES[args.dungeon]
            if args.reason and not args.resume:
                raise LayoutError("--reason goes with --resume, after a world that ended by itself")
            if args.shown_by and not args.judge:
                raise LayoutError("--shown-by goes with --judge")
            if args.judge:
                report = sets.rejudge(layout, table, args.judge, **(dict(shown_by=args.shown_by) if args.shown_by else {}))
            else:
                report = sets.run(layout, table, only=tuple(args.only) if args.only else None, resume=args.resume,
                                  seeds=args.seeds, mode=args.mode, reason=args.reason)
            state = ("passed" if report["ok"] else f"paused: {report['paused']}" if report.get("paused")
                     else "partial run (" + ", ".join(f"{k} {v}" for k, v in report["partial"].items())
                     + "): no gate verdict" if report.get("partial") and not report.get("left") else "NOT passed")
            print(f"{table.label} sets: {state} ({report['out']})")
            for end in report.get("earlier_ends", []):
                print(f"     an earlier run's {sets.how_ended(end)[4:]}: {end['folder']}, {end['when']}, {end['at']}: "
                      + end.get("reason", "no reason yet"))
            if report.get("mode"):
                print(f"     mode: {report['mode']}")
            if report.get("limit"):
                print(f"     limit: {report['limit']}")
            used = report.get("stimuli_report")
            folders = [a["folder"] for a in report.get("attempts", [])]
            if used and used not in folders:  # none was found, and why
                print(f"     stimuli: {used}")
            for a in report.get("attempts", []):
                if a.get("failing"):
                    held = (", void or not is unknown, not counted" if a.get("void_error") else
                            ", void, not counted" if a.get("voids") else "")
                    print(f"     failing stimulus line in {a['folder']}{held}: "
                          + ", ".join(f"{gate} ({detail})" for gate, detail in a["failing"].items()))
                if a.get("unread_lines"):
                    word = a.get("clearing")
                    held = ("void, not counted" if word is None else f"held ({word['unread']})" if "unread" in word else
                            f"cleared by {word['by']} ({word['reason']})")
                    print(f"     unread stimulus lines in {a['folder']}, {held}: " + "; ".join(a["unread_lines"]))
                if a.get("guarded_lines"):
                    print(f"     stimulus lines in {a['folder']}, void by the runner's own guard, not counted: "
                          + "; ".join(a["guarded_lines"]))
            if others := [name for name in folders if name != used]:
                print("     other attempts of this build (report.json): " + ", ".join(others))
            if report.get("left"):
                print("     left: " + ", ".join(f"{k} {v}" for k, v in report["left"].items()))
            if held := report.get("voids"):
                lost = sum(v["result"] in sets.VOID_LOSSES for v in held)
                print("     void: " + ", ".join(f"{v['set']} {v['seed']} {v['result']} ({v['void']})" for v in held)
                      + f"; losses: {lost} of {len(held)}")
            for end in report.get("world_ended", []):
                print(f"     {sets.how_ended(end)} {end['when']}: {end.get('reason', 'no reason yet')} ({end['log']})")
            for key in ("void_cap", "void_error"):
                if report.get(key):
                    print(f"     {report[key]}")
            for key in (*sets.RUN_ERRORS, "judge_error"):
                if report.get(key):
                    print(f"     {key}: {report[key]}")
            if report.get("stopped") is False:
                print("     its world was not seen down")
            if why := report.get("taken_over", {}).get("unread"):
                print(f"     how the run ended is not known ({why}); only --resume can say it")
            for line in sets.shown_text(report):
                print(f"     {line}")
            for gate in report.get("gates", []):
                print(f"     {gate['name']}: {gate['verdict']} ({gate['detail']})")
            return 0 if report["ok"] else 1
        elif command == "full-run":
            from . import full_run, sets
            report = full_run.run(layout, sets.TABLES[args.dungeon], args.seed)
            print(full_run.text(report), end="")
            return 0 if report["ok"] else 1
        elif command == "diag":
            from . import brc_diag
            if args.reason and not args.resume:
                raise LayoutError("--reason goes with --resume, after a world that ended by itself")
            if args.report:
                if args.only or args.follow or args.follow_again:
                    raise LayoutError("--report reads the whole run again: it takes no --only, --follow or "
                                      "--follow-again")
                report = brc_diag.reread(args.report)
            else:
                report = brc_diag.run(layout, only=tuple(args.only) if args.only else None, resume=args.resume,
                                      follow=args.follow, follow_again=args.follow_again, at_once=args.at_once,
                                      reason=args.reason)
            print(brc_diag.text(report), end="")
            asked = set(args.only or brc_diag.NAMES) & set(report["left"])
            return 1 if asked or any(k in report for k in brc_diag.ERRORS) else 0
        elif command == "patrolrez":
            from . import patrolrez_run
            report = patrolrez_run.run(layout, only=tuple(args.only) if args.only else None, go_on=args.go_on)
            print(patrolrez_run.text(report), end="")
            return 0 if report["ok"] else 1
        elif command == "brc-rounds":
            from . import brc_diag, brc_rounds
            if args.report:
                if args.only or args.reason or args.plan:
                    raise LayoutError("--report reads the whole folder again: it takes no --only, no --reason and no "
                                      "--plan")
                report = brc_rounds.reread(args.report)
            else:
                report = brc_rounds.run(layout, plan=args.plan, only=tuple(args.only) if args.only else None,
                                        resume=args.resume, reason=args.reason)
            print(brc_rounds.text(report), end="")
            asked = set(args.only or report["left"]) & set(report["left"])
            return 1 if asked or any(k in report for k in brc_diag.ERRORS) else 0
        elif command == "brc-control":
            from . import brc_control, brc_diag
            if args.report:
                if args.only or args.reason:
                    raise LayoutError("--report reads the whole folder again: it takes no --only and no --reason")
                report = brc_control.reread(args.report)
            else:
                report = brc_control.run(layout, only=tuple(args.only) if args.only else None, resume=args.resume,
                                         reason=args.reason)
            print(brc_control.text(report), end="")
            return 1 if (brc_control.not_shown(report, args.only)
                         or any(k in report for k in brc_diag.ERRORS)) else 0
        elif command == "brc-live":
            from . import brc_live
            report = (brc_live.write(args.report) if args.report else
                      brc_live.run(layout, args.reading, resume=args.resume, reason=args.reason))
            print(brc_live.text(report), end="")
            return 1 if report["left"] or any(report.get(k) for k in ("error", "paused", "shutdown_error")) else 0
        elif command == "vehicle-acceptance":
            from .vehicles import run as run_vehicles
            report = run_vehicles(layout, scenarios=tuple(args.scenario) if args.scenario else ("leviathan", "malygos"))
            print(f"Vehicle acceptance: {'passed' if report['ok'] else 'NOT passed'} ({report['out']})")
            return 0 if report["ok"] else 1
        elif command == "sota-acceptance":
            from .sota import run as run_sota
            report = run_sota(layout, size=args.size, matches=args.matches, negative=not args.no_negative,
                              ab_baseline=not args.no_ab_baseline, probe=args.probe,
                              switch_off=not args.no_switch_control, led=not args.no_led)
            for case in report["cases"]:
                print(f"{'ok  ' if case['ok'] else 'FAIL'} {case['name']}")
                for problem in case["problems"]:
                    print(f"     {problem}")
            for key in ("series", "pmon"):
                verdict = report[key]
                print(f"{key}: " + ("skipped" if verdict.get("skipped") else "ok" if verdict["ok"] else
                                    "FAILED: " + "; ".join(verdict["problems"])))
            if report.get("error"):
                print(f"error: {report['error']}")
            print(f"SotA acceptance: {'passed' if report['ok'] else 'NOT passed'} ({report['out']})")
            return 0 if report["ok"] else 1
        elif command == "yogg-acceptance":
            from .yogg import run as run_yogg
            report = run_yogg(layout, profile=args.profile)
            print(f"Yogg wave: {'passed' if report['ok'] else 'NOT passed'} ({report['out']})")
            return 0 if report["ok"] else 1
        elif command == "poison-acceptance":
            from .poison import gate as gate_poison, group_rez_note
            report = gate_poison(layout, case=args.case, runs=args.runs, baseline=args.baseline)
            if args.baseline:
                print(f"Living Poison {args.case} red baseline: {report['red_runs']}/{args.runs} runs met the ledge's "
                      f"hold and failed on it; {'passed' if report['ok'] else 'NOT passed'} ({report['out']})")
            else:
                print(f"Living Poison {args.case}: {report['passed_runs']}/{args.runs} runs passed"
                      + (" (a sample, not a pass)" if report["sample_only"] else "")
                      + f"; {'passed' if report['ok'] else 'NOT passed'}" + group_rez_note(report)
                      + f" ({report['out']})")
            return 0 if report["ok"] else 1
        elif command == "humanizer-ab":
            from .humanizer import run as run_humanizer, summary_line
            report = run_humanizer(layout, case=args.case, pairs=args.pairs, flip=args.flip)
            print(summary_line(report))
            for problem in report["problems"] + [f"note: {n}" for n in report["notes"]]:
                print(f"     {problem}")
            return 0 if report["ok"] else 1
        elif command == "deathwhisper-ab":
            from .deathwhisper import judge as judge_deathwhisper, receipts_out, run as run_deathwhisper, summary_line
            report = (judge_deathwhisper(args.receipts, out=receipts_out(layout)) if args.receipts
                      else run_deathwhisper(layout, pairs=args.pairs))
            print(summary_line(report))
            for problem in report["problems"] + [f"note: {n}" for n in report["notes"]]:
                print(f"     {problem}")
            return 0 if report["ok"] else 1
        elif command == "gate-campaign":
            from .campaign import run as run_campaign
            from .poison import group_rez_note
            report = run_campaign(layout, gate=args.gate, runs=args.runs)
            print(f"Gate campaign: {'passed' if report['ok'] else 'NOT passed'}" + group_rez_note(report)
                  + f" ({report['out']})")
            return 0 if report["ok"] else 1
        elif command == "pb-acceptance":
            from .pbharness import DEFAULT_SCENARIOS, HarnessError, prepare_checked
            from .pbharness import run as run_harness
            try:
                if args.prepare_only:
                    prepare_checked(layout, fresh=args.fresh_db)
                    return 0
                report = run_harness(layout, scenarios=args.scenarios or DEFAULT_SCENARIOS, timeout=args.timeout,
                                     fresh_db=args.fresh_db)
            except HarnessError as e:
                print(f"realm pb-acceptance: {e}", file=sys.stderr)
                return 1
            for result in report.get("results") or []:
                if isinstance(result, dict):
                    step = f" (failed step {result.get('failedStep')!r})" if result.get("passed") is not True else ""
                    print(f"{'ok  ' if result.get('passed') is True else 'FAIL'} {result.get('name')}{step}")
            for problem in report["problems"]:
                print(f"     {problem}")
            print(f"Playerbots harness: {'passed' if report['ok'] else 'NOT passed'} "
                  f"(exit {report.get('exit_code')}; {report['out']})")
            return 0 if report["ok"] else 1
        elif command == "valithria-encounter":
            from .raids import ENCOUNTER_RUNS, encounter
            report = encounter(layout, tuple(args.runs or ENCOUNTER_RUNS), item_level=args.item_level,
                               owner_buffs=args.owner_buffs)
            for r in report["runs"]:
                print(f"{'ok  ' if r['ok'] else 'FAIL'} {r['name']}: {json.dumps(r['summary'])}")
                for problem in r["problems"]:
                    print(f"     {problem}")
            print(f"Valithria encounter: {'ran' if report['ok'] else 'NOT complete'} ({report['out']})")
            return 0 if report["ok"] else 1
        elif command == "provision":
            manifest = None
            if args.scenario:
                from ..scenario import load_manifest
                m = load_manifest(args.scenario)
                manifest = (args.scenario.resolve(), m.sha256)
            if not args.configs_only:
                provision.stage_binaries(layout)
            provision.write_configs(layout, manifest, only=set(args.only) if args.only else None)
        elif command == "sql-load":
            provision.load_sql(layout, args.file, args.schema)
        elif command == "schema-build":
            return 0 if world.dry_run(layout) == 0 else 1
        elif command == "accounts":
            provision.ensure_accounts(layout, args.fixture_account)
            provision.set_realm(layout)
        elif command == "world-start":
            world.start(layout)
        elif command == "world-stop":
            world.stop(layout)
        elif command == "world-status":
            print(json.dumps(world.status(layout), indent=2))
        elif command == "ra":
            with world.ra(layout) as client:
                print(client.command(" ".join(args.text)))
        return 0
    except (mysql.MysqlError, LayoutError, world.WorldError, RaError, OSError) as e:
        print(f"realm {command}: {e}", file=sys.stderr)
        return 1
