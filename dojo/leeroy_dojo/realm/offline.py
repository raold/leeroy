"""A real offline job, synthetic guild and observed boss state on the isolated realm."""
from __future__ import annotations

import json
import math
from pathlib import Path
import shutil
import time
import uuid

from . import conf, mysql, provision, raids, world
from .layout import LayoutError, read_conf
from .ra import RaError
from .mechanics import MechanicConnection
from .offline_anchor import (ANCHOR_FALL, ANCHOR_FALL_DEAD, TARGETS as ANCHOR_TARGETS, dead_window_closed,
                             drop_command, drop_due, drop_refused, lower_spire_passed)
from .offline_fixture import FixtureCheckpoint
from .offline_hall import HALL, overdue as hall_overdue
from .offline_toc import (ANUB_WIPE, ANUB_WIPE_AFTER_S, anub_engaged, surface_agrees, surface_lines, track_latch,
                          wipe_refused)

TARGETS = {"toc-beasts": ("toc", 649, 0), "ulduar-xt": ("ulduar", 603, 3),
           "offline-native-stall": ("offline-native-stall", 649, None),
           "toc-anub-intro": ("toc-anub-intro", 649, None),
           "toc-anub-pass": ("toc-anub-pass", 649, None),
           "naxx-gothik-pass": ("naxx-gothik-pass", 533, None),
           "naxx-gothik-pass-control": ("naxx-gothik-pass-control", 533, None),
           # Offline hazards phase 1 (offline_hall.py): the raid's own crossing of the Living Poison hall.
           HALL: (HALL, 533, None),
           "toc-full": ("toc-full", 649, None), "ulduar-full": ("ulduar-full", 603, None),
           "toc-full-anub-wipe": ("toc-full", 649, None),
           "ulduar-route": ("ulduar-full", 603, None),
           "toc-slime-pools": ("toc", 649, None), "toc-slime-pools-control": ("toc", 649, None),
           "icc-deathwhisper": ("icc", 631, 1), "icc-gunship": ("icc", 631, 2),
           "icc-valithria": ("icc", 631, 10), "icc-valithria-frontier": ("icc-valithria-frontier", 631, 10),
           "offline-reserves": ("toc-reserves", 649, None),
           "ulduar-restart": ("ulduar", 603, None), "ulduar-tank-restart": ("ulduar", 603, None),
           "ulduar-forced-tank-restart": ("ulduar", 603, None),
           "icc-saurfang-intro": ("icc-saurfang-intro", 631, None),
           "icc-saurfang-intro-control": ("icc-saurfang-intro-control", 631, None),
           # #628's proof of dc 0014 (offline_anchor.py): icc-deathwhisper with the tank put under the Lower Spire floor.
           ANCHOR_FALL: (ANCHOR_FALL, 631, 1), ANCHOR_FALL_DEAD: (ANCHOR_FALL_DEAD, 631, None)}
SAURFANG = {"icc-saurfang-intro", "icc-saurfang-intro-control"}

# Ulduar's production offline route currently supports five encounters.
# The omitted nine remain explicitly unverified, never counted as kills.
FULL_ROUTES = {"toc-full": (5, tuple(range(5))), "toc-full-anub-wipe": (5, tuple(range(5))),
               "ulduar-full": (14, tuple(range(14))),
               "ulduar-route": (14, (1, 2, 3, 5, 6))}


def parse_status(reply):
    rows = [line.removeprefix("dojo-offline ") for line in reply.splitlines() if line.startswith("dojo-offline ")]
    if len(rows) != 1:
        raise world.WorldError("offline native observation missing or ambiguous")
    value = json.loads(rows[0])
    if value.get("kind") != "dojo-offline-observation" or value.get("format") != 1:
        raise world.WorldError("unsupported offline observation")
    return value


def reached(observation, *, target, token):
    """Only the actual instance boss state counts. A request or kill count cannot stand in for it."""
    _, map_id, boss = TARGETS[target]
    if observation.get("token") != token or observation.get("error") or type(observation.get("samples")) is not int or observation["samples"] < 10:
        return False
    native = observation.get("native", {})
    event = native.get("event", {})
    instance = event.get("instance_id", 0)
    if event.get("id") != token or type(instance) is not int or instance <= 0:
        return False
    if target in {"naxx-gothik-pass", "naxx-gothik-pass-control"}:
        from .offline_naxx import reached_naxx
        return reached_naxx(observation, control=target.endswith("-control"))
    if target == HALL:
        from .offline_hall import reached_hall
        return reached_hall(observation)
    if target == "toc-anub-intro":
        from .offline_toc import reached_intro
        return reached_intro(observation)
    if target == "toc-anub-pass":
        from .offline_toc import reached_anub
        return reached_anub(observation)
    if target == "offline-native-stall":
        from .offline_stall import reached_stall
        return reached_stall(observation)
    if target in SAURFANG:
        from .offline_icc import reached_saurfang
        return reached_saurfang(observation, control=target.endswith("-control"))
    if target in ANCHOR_TARGETS:
        # The dead variant's window is closed by the run loop (dead_window_closed); the live one is icc-deathwhisper's
        # kill after the tank was put under the floor.
        if target == ANCHOR_FALL_DEAD or (observation.get("anchor_drop") or {}).get("state") != "landed":
            return False
    if target in FULL_ROUTES:
        count, required = FULL_ROUTES[target]
        states = native.get("boss_states")
        reason = "cleared_reachable" if target == "ulduar-route" else "cleared"
        if TARGETS[target][0] == "toc-full":
            twins = observation.get("toc_twins", {})
            if (twins.get("enabled") is not True or type(twins.get("active_samples")) is not int
                    or twins["active_samples"] < 10 or twins.get("essence_seen") != [True] * 10
                    or any(type(value) is not bool for value in twins.get("essence_seen", []))):
                return False
        return (native.get("active") is False and native.get("cleanup") is True
                and native.get("map") == map_id and event.get("state") == "done"
                and event.get("reason") == reason and type(event.get("kills")) is int
                and event["kills"] >= len(required) and isinstance(states, list) and len(states) == count
                and all(type(s) is int and s in range(6) for s in states)
                and all(states[i] == 3 for i in required)
                and all(states[i] in (0, 3, 5) for i in range(count) if i not in required)
                and (observation.get("scripted_wipe") is False if target != ANUB_WIPE else
                     # The forced wipe at Anub'arak, then the ordinary job's own clear.
                     observation.get("scripted_wipe") is True and observation.get("wipe_boss") == 4
                     and type(observation.get("wipe_killed")) is int and observation["wipe_killed"] > 0
                     and type(event.get("wipes")) is int and event["wipes"] >= 1))
    if native.get("stage") != "running":
        return False
    bodies = observation.get("bodies", [])
    if target == "icc-valithria-frontier":
        frontier = observation.get("valithria_frontier", {})
        if (type(event.get("wipes")) is not int or event["wipes"] != 0
                or frontier.get("state") != "ready" or frontier.get("setup_strategies_restored") is not True
                or any(type(frontier.get(k)) is not int or frontier[k] < 0
                       for k in ("measured_ms", "heals", "healing", "start_health", "peak_health", "setup_completed_mask"))
                or frontier["setup_completed_mask"] != 0 or frontier["heals"] < 2 or frontier["healing"] == 0
                or frontier["start_health"] == 0 or frontier["peak_health"] <= frontier["start_health"]
                or frontier["measured_ms"] < 1000):
            return False
        actors = [b for b in bodies if b.get("slot") in range(1, 11)]
        if (len(actors) != 10 or len({b.get("guid") for b in actors}) != 10
                or native.get("driver") is not True or native.get("elected") != native.get("leader")
                or type(native.get("leader")) is not int or native["leader"] <= 0
                or any(type(b.get("guid")) is not int or b["guid"] <= 0
                       or b.get("owned") is not True or b.get("pinned") is not True
                       or b.get("map") != map_id or b.get("instance") != instance for b in actors)):
            return False
    if target in {"toc-slime-pools", "toc-slime-pools-control"}:
        slime = observation.get("slime", {})
        negative = target == "toc-slime-pools-control"
        counts = ("max_gap_ms", "inside_samples", "escapes", "outside_ms", "hits", "late_hits", "unknown_hits")
        if (any(type(slime.get(k)) is not int or slime[k] < 0 for k in counts)
                or slime.get("mechanics_enabled") is not (not negative)
                or not 0 < slime["max_gap_ms"] <= 200 or slime["unknown_hits"] != 0):
            return False
        actors = [b for b in bodies if b.get("slot") in range(1, 11)]
        if (len(actors) != 10 or len({b.get("guid") for b in actors}) != 10
                or any(type(b.get("guid")) is not int or b["guid"] <= 0 or b.get("alive") is not True
                       or b.get("owned") is not True or b.get("pinned") is not True
                       or b.get("map") != 649 or b.get("instance") != instance for b in actors)):
            return False
        pools = slime.get("pools")
        if not isinstance(pools, list) or not pools:
            return False
        grew = False
        for pool in pools:
            if (not isinstance(pool, dict)
                    or any(type(pool.get(k)) is not int or pool[k] < 0 for k in ("guid", "casts", "age_ms", "last_ms"))
                    or pool["guid"] <= 0 or pool["casts"] == 0
                    or any(type(pool.get(k)) not in (int, float) or not math.isfinite(pool[k]) or pool[k] <= 0
                           for k in ("minimum_radius", "maximum_radius"))):
                return False
            if pool["maximum_radius"] < pool["minimum_radius"]:
                return False
            if pool["casts"] >= 15 and pool["age_ms"] >= 20000 and pool["last_ms"] <= 1500:
                grew = grew or pool["maximum_radius"] - pool["minimum_radius"] >= 4
        if negative:
            return slime["hits"] > 0
        return (grew and slime["inside_samples"] > 0 and slime["escapes"] > 0
                and slime["outside_ms"] >= 3000 and slime["late_hits"] == 0)
    if target in {"ulduar-restart", "ulduar-tank-restart", "ulduar-forced-tank-restart"}:
        forced = target == "ulduar-forced-tank-restart"
        if (forced and observation.get("tank_swap_forced") is not True) or (not forced and observation.get("tank_swap_forced") is True):
            return False
        if target != "ulduar-restart" and not (
                observation.get("wipe_boss") == 2 and type(observation.get("main_tank_at_wipe")) is int
                and observation["main_tank_at_wipe"] > 0
                and observation["main_tank_at_wipe"] != native.get("leader")
                and observation.get("main_tank") == native.get("leader")):
            return False
        members = native.get("bodies", [])
        before = observation.get("restarts_at_wipe")
        expected = {b.get("guid") for b in bodies if b.get("slot") in range(1, 11)}
        return (observation.get("scripted_wipe") is True and observation.get("restarting_seen") is True
                and type(before) is int and before >= 0 and type(native.get("restarts")) is int and native["restarts"] == before + 1
                and type(native.get("stage_ms")) is int and native["stage_ms"] >= 5000
                and type(native.get("leader")) is int and native["leader"] > 0
                and native.get("driver") is True and native.get("elected") == native.get("leader")
                and len(expected) == 10 and None not in expected and len(members) == 10
                and {b.get("guid") for b in members} == expected
                and all(b.get("present") is True and b.get("alive") is True and b.get("map") == map_id
                        and b.get("instance") == instance for b in members))
    if target == "offline-reserves":
        reserve = next((b for b in bodies if b.get("slot") == 11), {})
        members = native.get("bodies", [])
        expected = {b.get("guid") for b in bodies if b.get("slot") in (*range(1, 10), 11)}
        return (type(native.get("stage_ms")) is int and native["stage_ms"] >= 5000 and len(members) == 10
                and len(expected) == 10 and None not in expected and {b.get("guid") for b in members} == expected
                and native.get("elected") == native.get("leader") and reserve.get("guid") is not None
                and any(b.get("guid") == reserve["guid"] for b in members)
                and reserve.get("alive") is True and reserve.get("owned") is True
                and reserve.get("grouped") is True and type(reserve.get("master")) is int and reserve["master"] > 0
                and all(b.get("present") is True and b.get("alive") is True and b.get("map") == map_id
                        and b.get("instance") == instance for b in members))
    return any(b.get("slot") == 1 and b.get("map") == map_id and b.get("instance") == instance
               and len(b.get("bosses", [])) > boss and b["bosses"][boss] == 3 for b in bodies)


def _set(layout, name, values):
    path = layout.configs / name
    path.write_text(conf.render(path.read_text(encoding="utf-8"), values), encoding="utf-8")


def pmon_begin(client, layout):
    """Switch playerbots' performance monitor on (`pmon toggle` flips it, so only from the conf's off) and zero it.
    Returns the time the sample starts from."""
    started = time.time()
    if read_conf(layout.configs / "modules/playerbots.conf").get("Playerbots.PerfMonEnabled", "0") == "0":
        client.command("playerbots pmon toggle")
    client.command("playerbots pmon reset")
    return started


def pmon_capture(client, layout, out, started, name="pmon_total.json"):
    """Write the monitor's totals (`pmon stack`) and keep a copy in the run's folder; a stale or empty one is refused."""
    client.command("playerbots pmon stack")
    stats_path = layout.logs / "pmon_total.json"
    stats = json.loads(stats_path.read_text(encoding="utf-8"))
    if (stats.get("enabled") is not True or type(stats.get("generatedAt")) is not int
            or stats["generatedAt"] < int(started)
            or type(stats.get("fullTickCount")) is not int or stats["fullTickCount"] <= 0):
        raise world.WorldError("native performance sample missing or stale")
    shutil.copyfile(stats_path, out / name)
    return name


def configure_full_raid_features(layout, target):
    """An offline full clear must exercise the candidate, even from an older config snapshot."""
    features = ({"Playerbots.TwinValkyrInteractions": "1", "Playerbots.TocWormSupport": "1"}
                if TARGETS.get(target, ("",))[0] == "toc-full" else {})
    if features:
        _set(layout, "modules/playerbots.conf", features)
    return features


def retain_runtime_logs(layout, out, started_at):
    """A pre-boot failure must not attach the preceding trial's native logs."""
    retained = {}
    if started_at is None:
        return retained
    for name in ("Server.log", "DungeonClear.log", "Playerbots.log", "WormRoutes.log"):
        path = layout.logs / name
        if path.is_file() and path.stat().st_mtime >= started_at:
            destination = out / name
            shutil.copyfile(path, destination)
            retained[name] = raids.fingerprint(destination)
    return retained


def saurfang_lines(report, out, target, started_at):
    """dungeon-clear's own intro lines for the measured instance must agree with the native verdict."""
    from .offline_icc import intro_lines, lines_agree
    gate = (report.get("milestone") or report.get("terminal") or {}).get("saurfang_intro", {})
    instance = gate.get("instance")
    path = out / "DungeonClear.log"
    if type(instance) is not int or instance <= 0 or not path.is_file() or started_at is None:
        report["saurfang_lines"] = None
        return False
    # The log is appended across worlds and instance ids restart: count only this boot's lines.
    since = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(int(started_at)))
    counts = intro_lines(path.read_text(encoding="utf-8", errors="replace"), instance, since)
    report["saurfang_lines"] = counts
    return lines_agree(counts, control=target.endswith("-control"), candidate_intro=gate.get("candidate_intro"))


def anub_wipe_lines(report, out, started_at):
    """dc 0011's lines for the measured instance: surface pull before the forced wipe, ordinary path after."""
    instance = ((report.get("milestone") or report.get("terminal") or {}).get("native", {})
                .get("event", {}).get("instance_id"))
    path = out / "DungeonClear.log"
    wiped = report.get("anub_wipe_at")
    if type(instance) is not int or instance <= 0 or not path.is_file() or started_at is None or wiped is None:
        report["surface_lines"] = None
        return False
    stamp = lambda at: time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(int(at)))
    counts = surface_lines(path.read_text(encoding="utf-8", errors="replace"), instance, stamp(started_at), stamp(wiped))
    report["surface_lines"] = counts
    return surface_agrees(counts, report.get("surface_latch", {}))


def _fixture_accounts(layout, log):
    provision.ensure_accounts(layout, "DOJORAID", log=log)
    accounts = provision.ensure_accounts(layout, "RNDBOTDOJO", log=log)
    account = accounts["RNDBOTDOJO"]
    if type(account) is not int or account <= 0:
        raise LayoutError("synthetic random-bot account was not identified")
    # Startup clears type-1 assignments when MaxRandomBots=0. The native fixture
    # registers this one fixed account after startup, before ordinary pinning.


def prepare_fixture(layout, log=print):
    """Restore a proven synthetic checkpoint or prepare it through the native factory."""
    checkpoint = FixtureCheckpoint(layout)
    prepared = checkpoint.restore()
    if prepared is None:
        world.start(layout, log=log)
        with world.ra(layout) as client:
            if "dojo offline: started" not in client.command("dojo offline prepare"):
                raise world.WorldError("synthetic guild preparation refused")
            deadline = time.monotonic() + 360
            while time.monotonic() < deadline:
                prepared = parse_status(client.command("dojo offline status"))
                if prepared.get("error"):
                    raise world.WorldError(prepared["error"])
                if prepared.get("state") == "prepared":
                    break
                time.sleep(0.5)
            else:
                raise world.WorldError("synthetic guild preparation timed out")
        world.stop(layout, log=log)
        checkpoint.save(prepared)
    if type(prepared.get("guild")) is not int or prepared["guild"] <= 0 or type(prepared.get("owner")) is not int or prepared["owner"] <= 0:
        raise world.WorldError("preparation did not identify the synthetic guild")
    return prepared, checkpoint.digest(checkpoint.receipt)


def run(layout, *, target, toc_worm_support=False, profile=False, baseline=False, reference=None, log=print):
    if target not in TARGETS:
        raise LayoutError("unsupported offline target")
    hall_timing = None
    if target != HALL and (baseline or reference is not None):
        raise LayoutError("--baseline and --reference are for naxx-poison-hall")
    if baseline and reference is not None:
        raise LayoutError("a red baseline is judged on its own; --reference is for candidate runs")
    if target == HALL and not baseline:
        # A candidate's engagement bound comes from the red runs (offline_hall.timing): refuse before spending a run
        # without one.
        from .offline_hall import timing
        hall_timing, why = timing([Path(path) for path in reference or []])
        if hall_timing is None:
            raise LayoutError(f"naxx-poison-hall candidate runs need --reference <1-3 red runs' report.json>: {why}")
    if toc_worm_support and TARGETS[target][0] not in {"toc", "toc-full"}:
        raise LayoutError("worm support requires a ToC encounter target")
    if world.running(layout):
        raise world.WorldError("offline acceptance requires a stopped dedicated dojo realm")
    preflight = world.preflight(layout)
    mysql.verify_identity(layout, mysql.Client(layout, layout.server.root_cnf))
    configured = json.loads((Path(layout.roots["build"]) / "dojo-configure.json").read_text(encoding="utf-8"))
    if not configured.get("offline_acceptance") or "dungeonclear" not in layout.roots:
        raise LayoutError("requires an attested OfflineAcceptance build and isolated dungeonclear checkout")
    source = raids.provenance(layout)
    settings = read_conf(layout.configs / "modules/mod_leeroy.conf")
    if settings.get("Leeroy.Enable") != "0" or settings.get("Leeroy.Bridge.Host") != "127.0.0.1" or settings.get("Leeroy.Bridge.Port") != str(layout.ports.get("leeroy")):
        raise LayoutError("provision the disabled isolated guild and separate bridge endpoint first")
    _fixture_accounts(layout, log)
    token = "dojo-" + uuid.uuid4().hex
    out = layout.data / "runs" / (time.strftime("%Y%m%d_%H%M%S") + "-offline-" + token)
    out.mkdir(parents=True, exist_ok=False)
    report = dict(kind="dojo-offline-acceptance", format=1, ok=False, source=source, preflight=preflight,
                  token=token, target=target, toc_worm_support=toc_worm_support,
                  out=str(out), reached=False, cleanup=False, stopped=False)
    report["profile_requested"] = profile
    if target == HALL:
        report["hall_baseline"] = baseline
        report["hall_timing"] = hall_timing
    if target in FULL_ROUTES:
        count, required = FULL_ROUTES[target]
        report["route"] = dict(required_bosses=required, unverified_bosses=[i for i in range(count) if i not in required],
                               scope="supported_offline_route" if target == "ulduar-route" else "all_encounters")
    feed = None
    runtime_started_at = None
    try:
        prepared, report["fixture_checkpoint_sha256"] = prepare_fixture(layout, log)
        report["fixture"] = prepared
        # The native driver creates its character, but account creation queues
        # an async write and its immediate lookup can fail. Provision the fixed
        # account while stopped, after restoring any older fixture checkpoint.
        provision.ensure_accounts(layout, "DOJODRIVER", log=log)
        _set(layout, "modules/mod_leeroy.conf", {"Leeroy.Enable": "1", "Leeroy.GuildId": str(prepared["guild"]),
                                                "Leeroy.HumanGuid": str(prepared["owner"]),
                                                "Leeroy.Mechanics.Enable": "0" if target == "toc-slime-pools-control" else "1",
                                                "Leeroy.Hazards.Enable": "1"})
        if target in {"icc-valithria", "icc-valithria-frontier"}:
            _set(layout, "modules/mod_dungeon_clear.conf", {"DungeonClear.OfflineValithria": "1"})
        report["candidate_features"] = configure_full_raid_features(layout, target)
        report["run_source"] = raids.provenance(layout)
        feed = MechanicConnection(layout, guild=prepared["guild"], map_id=TARGETS[target][1])
        feed.__enter__()
        # The adapter's free-port preflight must finish before the world binds
        # those ports. Its real bridge client waits for the listener to open.
        runtime_started_at = time.time()
        world.start(layout, log=log)
        deadline = time.monotonic() + 30
        while not feed.ready and not feed.error and time.monotonic() < deadline:
            time.sleep(0.2)
        if not feed.ready:
            raise world.WorldError(feed.error or "candidate mechanic feed timed out")
        report["mechanic_feed"] = dict(features=feed.features, rules=feed.rules)
        with world.ra(layout) as client:
            profile_start = pmon_begin(client, layout) if profile else None
            scenario = TARGETS[target][0]
            if toc_worm_support:
                scenario = "toc-full-worms" if scenario == "toc-full" else "toc-worms"
            deadline = time.monotonic() + 120
            while time.monotonic() < deadline:
                reply = client.command(f"dojo offline start {scenario} {token}")
                if "dojo offline: started" in reply:
                    break
                if not any(code in reply for code in ("actors_pending", "driver_pending")):
                    raise world.WorldError(f"offline admission refused: {reply}")
                time.sleep(1)
            else:
                raise world.WorldError("offline admission timed out")
            log(f"offline {target}: observing {token}")
            deadline = time.monotonic() + (11100 if target in FULL_ROUTES else 3000)
            last_stage = None
            engaged_at = None
            with (out / "observations.jsonl").open("w", encoding="utf-8") as trace:
                while time.monotonic() < deadline:
                    observed = parse_status(client.command("dojo offline status"))
                    if not feed.ready or feed.error:
                        client.command("dojo offline stop")
                        raise world.WorldError("candidate mechanic connection lost; comparison is invalid")
                    observed["observed_at"] = time.time()
                    trace.write(json.dumps(observed, sort_keys=True) + "\n")
                    trace.flush()
                    if observed.get("error") and not report.get("gate_failure"):
                        report["error"] = observed["error"]
                        report["gate_failure"] = "native_fixture_error"
                        report["failure_observation"] = observed
                        client.command("dojo offline stop")
                        # Keep observing ordinary teardown so even a failed
                        # fixture has a verified cleanup receipt.
                    native = observed.get("native", {})
                    if observed.get("token") != token or native.get("event", {}).get("id") != token:
                        raise world.WorldError("offline run token changed")
                    stage = native.get("stage")
                    if target.startswith("naxx-gothik-pass") and not report.get("gate_failure"):
                        gate = observed.get("naxx_pass", {})
                        if gate.get("measured_ms", 0) > 600000 or native.get("event", {}).get("wipes", 0) > 0:
                            report["gate_failure"] = "naxx_pass_deadline_or_wipe"
                            report["failure_observation"] = observed
                            client.command("dojo offline stop")
                    if target == HALL and not report.get("gate_failure") and hall_overdue(observed):
                        report["gate_failure"] = "naxx_hall_deadline_or_wipe"
                        report["failure_observation"] = observed
                        client.command("dojo offline stop")
                    if (target in {"icc-valithria-frontier", *SAURFANG} and not report.get("gate_failure")
                            and native.get("event", {}).get("wipes", 0) > 0):
                        # A restart returns to a fresh ICC instance at Marrowgar.
                        # That unrelated full route cannot certify this prepared frontier.
                        report["gate_failure"] = "valithria_frontier_wipe"
                        report["failure_observation"] = observed
                        client.command("dojo offline stop")
                    if target == "toc-slime-pools" and not report.get("gate_failure"):
                        slime = observed.get("slime", {})
                        if slime.get("late_hits", 0) > 0 or slime.get("unknown_hits", 0) > 0:
                            report["gate_failure"] = "slime_damage_after_reaction_window_or_missing_cast"
                            report["failure_observation"] = observed
                            client.command("dojo offline stop")
                    if stage != last_stage:
                        log(f"offline {target}: {stage or native.get('event', {}).get('state', 'unknown')}")
                        last_stage = stage
                    if target in {"ulduar-restart", "ulduar-tank-restart", "ulduar-forced-tank-restart"} and not observed.get("scripted_wipe") and stage == "running":
                        leader = next((b for b in observed.get("bodies", []) if b.get("slot") == 1), {})
                        states = leader.get("bosses", [])
                        boss = 3 if target == "ulduar-restart" else 2
                        swapped = (type(observed.get("main_tank")) is int and observed["main_tank"] > 0
                                   and observed["main_tank"] != native.get("leader"))
                        if len(states) > boss and states[boss] == 1 and (target != "ulduar-tank-restart" or swapped):
                            # Admission rechecks live ownership, the exact engaged
                            # boss and every actor before the native test stimulus.
                            command = "wipe-tank-swap" if target == "ulduar-tank-restart" else "wipe"
                            if target == "ulduar-forced-tank-restart":
                                command = "wipe-force-tank-swap"
                            reply = client.command(f"dojo offline {command} {token}")
                            if "dojo offline: wiped" in reply:
                                log(f"offline {target}: applied scripted full-wipe stimulus")
                    if target == ANUB_WIPE and not report.get("gate_failure"):
                        track_latch(report.setdefault("surface_latch", {}), observed)
                        if anub_engaged(observed):
                            engaged_at = engaged_at or observed["observed_at"]
                            if observed["observed_at"] - engaged_at >= ANUB_WIPE_AFTER_S:
                                # Admission rechecks the engaged boss and every owned actor.
                                reply = client.command(f"dojo offline wipe-anub {token}")
                                if "dojo offline: wiped" in reply:
                                    report["anub_wipe_at"] = time.time()
                                    log(f"offline {target}: applied scripted full-wipe stimulus at Anub'arak")
                                else:
                                    # Each refusal code is logged once and counted; a stimulus that keeps being
                                    # refused fails the run as plumbing instead of waiting out the deadline.
                                    code, first, exhausted = wipe_refused(report.setdefault("anub_wipe_refusals", {}), reply)
                                    if first:
                                        log(f"offline {target}: wipe-anub refused: {code}")
                                    if exhausted:
                                        report["gate_failure"] = "anub_wipe_refused"
                                        report["failure_observation"] = observed
                                        client.command("dojo offline stop")
                        else:
                            engaged_at = None
                    if target in ANCHOR_TARGETS and not report.get("gate_failure"):
                        if report.get("anchor_drop_at") is None:
                            if drop_due(observed, target=target):
                                # Admission rechecks the trial, the floor, the raid out of combat and every owned actor.
                                reply = client.command(drop_command(target, token))
                                if "dojo offline: dropped" in reply:
                                    report["anchor_drop_at"] = time.time()
                                    log(f"offline {target}: put the tank under the Lower Spire floor")
                                else:
                                    code, first, exhausted = drop_refused(report.setdefault("anchor_drop_refusals", {}),
                                                                          reply)
                                    if first:
                                        log(f"offline {target}: drop refused: {code}")
                                    if exhausted:
                                        report["gate_failure"] = "anchor_drop_refused"
                                        report["failure_observation"] = observed
                                        client.command("dojo offline stop")
                            elif lower_spire_passed(observed):
                                report["gate_failure"] = "anchor_drop_never_applied"
                                report["failure_observation"] = observed
                                client.command("dojo offline stop")
                        elif target == ANCHOR_FALL_DEAD and not report["reached"]:
                            closed = dead_window_closed(observed, report["anchor_drop_at"], time.time())
                            if closed:
                                report["reached"] = True
                                report["milestone"] = observed
                                report["anchor_window"] = closed
                                client.command("dojo offline stop")
                    if not report.get("gate_failure") and reached(observed, target=target, token=token) and not report["reached"]:
                        feature = observed.get("toc_worm_support", {})
                        if toc_worm_support and (feature.get("requested") is not True
                                or type(feature.get("active_samples")) is not int or feature["active_samples"] < 10):
                            raise world.WorldError("requested worm support was not active during measurement")
                        report["reached"] = True
                        report["milestone"] = observed
                        if target not in FULL_ROUTES and target not in {"offline-native-stall", "toc-anub-pass"}:
                            client.command("dojo offline stop")
                    if not native.get("active", True):
                        if (target == HALL and observed.get("naxx_hall", {}).get("teardown_checked") is not True
                                and report.setdefault("hall_teardown_waits", 0) < 30):
                            # The fixture reads every member's strategies once all are back in the world.
                            report["hall_teardown_waits"] += 1
                            time.sleep(1)
                            continue
                        report["terminal"] = observed
                        report["cleanup"] = native.get("cleanup") is True
                        if target.startswith("naxx-gothik-pass"):
                            report["cleanup"] = report["cleanup"] and observed.get("naxx_pass", {}).get("strategies_restored") is True
                        if target in {"toc-anub-intro", "toc-anub-pass"}:
                            report["cleanup"] = report["cleanup"] and observed.get("toc_intro", {}).get("strategies_restored") is True
                        if target == HALL:
                            report["cleanup"] = report["cleanup"] and observed.get("naxx_hall", {}).get("strategies_restored") is True
                        if target == "offline-native-stall":
                            report["cleanup"] = report["cleanup"] and observed.get("native_stall", {}).get("released") is True
                        if target == "icc-valithria-frontier":
                            report["cleanup"] = report["cleanup"] and observed.get("valithria_frontier", {}).get("setup_strategies_restored") is True
                        if target in SAURFANG:
                            report["cleanup"] = report["cleanup"] and observed.get("saurfang_intro", {}).get("strategies_restored") is True
                        if (target == ANCHOR_FALL_DEAD and not report["reached"] and not report.get("gate_failure")
                                and (observed.get("anchor_drop") or {}).get("state") == "killed"):
                            # The job ended on its own after the corpse hold: that is what followed, recorded.
                            report["reached"] = True
                            report["anchor_window"] = "job_ended:" + str(native.get("event", {}).get("reason"))
                        if toc_worm_support:
                            report["cleanup"] = report["cleanup"] and observed.get("toc_worm_support", {}).get("restored") is True
                        if target == "offline-reserves":
                            reserve = next((b for b in observed.get("bodies", []) if b.get("slot") == 11), {})
                            report["reserve_returned"] = (reserve.get("map") == 0 and reserve.get("alive") is True
                                and reserve.get("grouped") is False and reserve.get("owned") is False and reserve.get("master") == 0)
                            report["cleanup"] = report["cleanup"] and report["reserve_returned"]
                        break
                    time.sleep(1)
                else:
                    client.command("dojo offline stop")
                    raise world.WorldError("offline runtime deadline exceeded")
            if profile:
                report["performance_file"] = pmon_capture(client, layout, out, profile_start)
        report["ok"] = report["reached"] and report["cleanup"]
    except (world.WorldError, RaError, OSError, ValueError) as error:
        report["error"] = str(error)
    finally:
        if feed is not None:
            feed.__exit__()
        try:
            if world.running(layout):
                world.stop(layout, log=log)
            report["stopped"] = not world.running(layout)
        except (world.WorldError, RaError, OSError) as error:
            report["shutdown_error"] = str(error)
        if report["stopped"]:
            _set(layout, "modules/mod_leeroy.conf", {"Leeroy.Enable": "0", "Leeroy.GuildId": "0", "Leeroy.HumanGuid": "0"})
            _set(layout, "modules/mod_dungeon_clear.conf", {"DungeonClear.OfflineValithria": "0"})
            # Preserve only native logs written after this trial attempted boot.
            report["native_logs"] = retain_runtime_logs(layout, out, runtime_started_at)
            if target in SAURFANG:
                report["ok"] = report["ok"] and saurfang_lines(report, out, target, runtime_started_at)
            if target == ANUB_WIPE:
                report["ok"] = report["ok"] and anub_wipe_lines(report, out, runtime_started_at)
            if target == HALL:
                # Judged whatever the run's outcome: a red receipt is the hits and deaths, even when the run timed out.
                from .offline_hall import judge as hall_judge
                hall_ok = hall_judge(report, out, baseline=baseline, timing=hall_timing)
                # Red is proven engaged or not: a baseline run passes on its own verdict (which needs cleanup) and a
                # clean run; a candidate also needs Grobbulus reached.
                report["ok"] = (hall_ok and "error" not in report) if baseline else (report["ok"] and hall_ok)
            if target in ANCHOR_TARGETS:
                # Judged whatever the run's outcome: a baseline's fan-out is the receipt's point even when it timed out.
                from .offline_anchor import judge as anchor_judge
                anchor_ok = anchor_judge(report, out, runtime_started_at)
                report["ok"] = report["ok"] and anchor_ok
        report["ok"] = report["ok"] and report["stopped"]
        (out / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report
