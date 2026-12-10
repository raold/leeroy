"""A dungeon-clear-led party crosses Naxxramas' Living Poison hall: crossing, resting and raising in its lanes.

The owner's live run (2026-12-05) lost 9 members and logged 5-12 `living_poison_minute hit_events` a minute with
mod-leeroy's hazard exit live, while single-bot dojo replays had claimed 0. The earlier gates used one bot behind a
teleporting leader; this one runs the production path: an online owner in the group, nine geared bots under him,
`dc on` with the elected tank, mod-leeroy enabled for the synthetic guild, and Smart Rest on as live runs it.

The same fixture judges any candidate build. A build without the fix is expected to fail and its numbers are kept
as a baseline; only the candidate's pass is a result.
"""
import json
from pathlib import Path
import re
import time
import uuid

from . import mysql, offline, raids, world
from .layout import LayoutError, read_conf
from .mechanics import MechanicConnection
from .ra import RaError

CASES = ("cross", "rest", "rez")
PARK_FRACTION = 0.90
POISON_MINUTE = re.compile(r"living_poison_minute map=533 instance=(\d+) window_ms=(\d+) hit_events=(\d+) "
                           r"bot_samples=(\d+) hazard_samples=(\d+)")
REZ_BLOCKED = re.compile(r"group_rez_blocked reason=(\w+) ")


def log_counts(text, instance):
    """What mod-leeroy's own log says about the measured instance: only counts and codes are read."""
    windows, blocked = [], {}
    for line in text.splitlines():
        found = POISON_MINUTE.search(line)
        if found and int(found.group(1)) == instance:
            windows.append(dict(window_ms=int(found.group(2)), hit_events=int(found.group(3)),
                                bot_samples=int(found.group(4)), hazard_samples=int(found.group(5))))
            continue
        found = REZ_BLOCKED.search(line)
        if found:
            blocked[found.group(1)] = blocked.get(found.group(1), 0) + 1
    return dict(windows=len(windows), hit_events=sum(w["hit_events"] for w in windows),
                bot_samples=sum(w["bot_samples"] for w in windows),
                hazard_samples=sum(w["hazard_samples"] for w in windows),
                group_rez_blocked=blocked)


def verdict(o, counts, *, token, case):
    """Plumbing problems mean the run measured nothing; behaviour problems are the candidate's failures."""
    plumbing, behavior = [], []

    def result():
        measured = dict(case=case, poison_hit_events=o.get("poison_hit_events"), log_hit_events=(counts or {}).get("hit_events"),
                        member_deaths=len(o.get("deaths", [])) if isinstance(o.get("deaths"), list) else None,
                        poison_deaths=sum(1 for d in o.get("deaths", []) if d.get("by_living_poison")) if isinstance(o.get("deaths"), list) else None,
                        crossed=o.get("crossed"), max_spread=o.get("max_spread"),
                        park_fraction=(o["in_park_samples"] / o["park_samples"]) if o.get("park_samples") else None,
                        raised=o.get("raised"), rez_casts_in_lane=o.get("rez_casts_in_lane"),
                        group_rez_blocked=(counts or {}).get("group_rez_blocked"),
                        exposure_samples=o.get("exposure_samples"), slime_seen_samples=o.get("slime_seen_samples"))
        return dict(ok=not plumbing and not behavior, problems=plumbing + behavior, plumbing_problems=plumbing,
                    behavior_problems=behavior, measured=measured)

    expected = dict(kind="dojo-poison-observation", format=1, token=token, state="done", ready=True, cleanup=True,
                    acted=True)
    for key, value in expected.items():
        if type(o.get(key)) is not type(value) or o[key] != value:
            plumbing.append(f"invalid {key}")
    if o.get("case") != case:
        plumbing.append("invalid case")
    for key in ("samples", "max_gap_ms", "instance", "poison_hit_events", "exposure_samples", "slime_seen_samples",
                "park_samples", "in_park_samples", "raised", "rez_casts_in_lane", "observe_ms"):
        if type(o.get(key)) is not int or o[key] < 0:
            plumbing.append(f"invalid {key}")
    for key in ("deaths", "rez_casts", "bodies"):
        if not isinstance(o.get(key), list):
            plumbing.append(f"invalid {key}")
    if not isinstance(o.get("failure"), str):
        plumbing.append("invalid failure")
    if plumbing:
        return result()
    if o["failure"]:
        plumbing.append(f"native fixture failure: {o['failure']}")
        return result()
    if o["samples"] < 20 or o["max_gap_ms"] > 1000:
        plumbing.append("continuous observation missing")
    if o["slime_seen_samples"] < 1:
        plumbing.append("no Living Poison slime was ever present near the party")
    if counts is None or not counts["windows"]:
        plumbing.append("mod-leeroy never logged living_poison_minute for the measured instance")
    elif not counts["hazard_samples"] or not counts["bot_samples"]:
        plumbing.append("hazard-aware bots never sampled a Living Poison: the owner's group was not aware")
    if plumbing:
        return result()
    if o["poison_hit_events"] or counts["hit_events"]:
        behavior.append("a member took Living Poison damage")
    poison_deaths = [d for d in o["deaths"] if d.get("by_living_poison")]
    if poison_deaths:
        behavior.append("a member died to the Living Poison")
    if case == "cross" and o.get("crossed") is not True:
        behavior.append("the party never walked the hall to its west end")
    if case == "rest":
        if o["park_samples"] < 100 or o["in_park_samples"] / o["park_samples"] < PARK_FRACTION:
            behavior.append("the party did not stay within 12 yards of its park")
    if case == "rez":
        if o["raised"] < 1:
            behavior.append("the dead member's body was never raised")
        if o["rez_casts_in_lane"]:
            behavior.append("a rez was cast where a slime stood")
        if not counts["group_rez_blocked"].get("hazard"):
            behavior.append("group rez never held a cast for the hazard")
    return result()


def parse_status(reply):
    rows = [line.removeprefix("dojo-poison ") for line in reply.splitlines() if line.startswith("dojo-poison ")]
    if len(rows) != 1:
        raise world.WorldError("native Living Poison observation missing or ambiguous")
    return json.loads(rows[0])


def run(layout, *, case, log=print):
    if case not in CASES:
        raise LayoutError("unsupported Living Poison case")
    if world.running(layout):
        raise world.WorldError("Living Poison acceptance requires a stopped dedicated dojo realm")
    preflight = world.preflight(layout)
    mysql.verify_identity(layout, mysql.Client(layout, layout.server.root_cnf))
    configured = json.loads((Path(layout.roots["build"]) / "dojo-configure.json").read_text(encoding="utf-8"))
    if not configured.get("offline_acceptance") or "dungeonclear" not in layout.roots:
        raise LayoutError("requires an attested OfflineAcceptance build and isolated dungeonclear checkout")
    source = raids.provenance(layout)
    settings = read_conf(layout.configs / "modules/mod_leeroy.conf")
    if settings.get("Leeroy.Enable") != "0" or settings.get("Leeroy.Bridge.Host") != "127.0.0.1" \
            or settings.get("Leeroy.Bridge.Port") != str(layout.ports.get("leeroy")):
        raise LayoutError("provision the disabled isolated guild and separate bridge endpoint first")
    offline._fixture_accounts(layout, log)
    token = "dojo-" + uuid.uuid4().hex
    out = layout.data / "runs" / (time.strftime("%Y%m%d_%H%M%S") + f"-poison-{case}-" + token)
    out.mkdir(parents=True, exist_ok=False)
    report = dict(kind="dojo-poison-acceptance", format=1, ok=False, source=source, preflight=preflight, token=token,
                  case=case, out=str(out), stopped=False, scope="one dungeon-clear-led party through the Living Poison hall")
    feed = None
    started_at = None
    try:
        prepared, report["fixture_checkpoint_sha256"] = offline.prepare_fixture(layout, log)
        report["fixture"] = prepared
        # As the live install runs: mod-leeroy on for the synthetic guild with its owner online and hazards on.
        # Smart Rest (on live) only in the rest case, where one wounded member latches the whole party where it
        # stands; the other cases measure the walk and the rez without a rest in the way.
        offline._set(layout, "modules/mod_leeroy.conf", {"Leeroy.Enable": "1", "Leeroy.GuildId": str(prepared["guild"]),
                                                       "Leeroy.HumanGuid": str(prepared["owner"]),
                                                       "Leeroy.Mechanics.Enable": "1", "Leeroy.Hazards.Enable": "1"})
        offline._set(layout, "modules/mod_dungeon_clear.conf", {"DungeonClear.SmartRest": "1" if case == "rest" else "0"})
        # The live install's cheats: bots are never short of food and drink, so a drink is not what holds the tank.
        offline._set(layout, "modules/playerbots.conf", {"Playerbots.BotCheats": '"food,taxi,raid"'})
        report["run_source"] = raids.provenance(layout)
        feed = MechanicConnection(layout, guild=prepared["guild"], map_id=533)
        feed.__enter__()
        started_at = time.time()
        world.start(layout, log=log)
        deadline = time.monotonic() + 30
        while not feed.ready and not feed.error and time.monotonic() < deadline:
            time.sleep(0.2)
        if not feed.ready:
            raise world.WorldError(feed.error or "candidate mechanic feed timed out")
        with world.ra(layout) as client:
            reply = client.command(f"dojo poison start {token} {case}")
            if "dojo poison: started" not in reply:
                raise world.WorldError(f"Living Poison fixture admission refused: {reply}")
            deadline = time.monotonic() + 900
            observed = {}
            with (out / "observations.jsonl").open("w", encoding="utf-8") as trace:
                while time.monotonic() < deadline:
                    observed = parse_status(client.command("dojo poison status"))
                    if not feed.ready or feed.error:
                        client.command("dojo poison abort")
                        raise world.WorldError("candidate mechanic connection lost; the run is invalid")
                    trace.write(json.dumps(observed | {"observed_at": time.time()}, sort_keys=True) + "\n")
                    trace.flush()
                    if observed.get("token") != token:
                        raise world.WorldError("Living Poison run token changed")
                    if observed.get("state") in {"done", "cleanup_failed"}:
                        break
                    time.sleep(0.5)
                else:
                    client.command("dojo poison abort")
                    raise world.WorldError("Living Poison fixture deadline exceeded")
        report["observation"] = observed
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
            offline._set(layout, "modules/mod_leeroy.conf", {"Leeroy.Enable": "0", "Leeroy.GuildId": "0", "Leeroy.HumanGuid": "0"})
            offline._set(layout, "modules/mod_dungeon_clear.conf", {"DungeonClear.SmartRest": "0"})
            offline._set(layout, "modules/playerbots.conf", {"Playerbots.BotCheats": '""'})
            report["native_logs"] = offline.retain_runtime_logs(layout, out, started_at)
        counts = None
        observed = report.get("observation")
        server_log = out / "Server.log"
        if observed and server_log.is_file() and type(observed.get("instance")) is int:
            counts = log_counts(server_log.read_text(encoding="utf-8", errors="replace"), observed["instance"])
        report["log_counts"] = counts
        if observed:
            report.update(verdict(observed, counts, token=token, case=case))
        report["ok"] = bool(report.get("ok")) and report["stopped"] and "error" not in report
        (out / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report
