"""The Halion arena's fidelity gate, and the scout that decides first whether the stored pulls can support one.

With a combat log (`extract --arena halion --log`) covering a pull with at least MIN_LOG_CARRIES bot carries, the
gate reads every carry from the log (carrier, start, end, the mark's stack, the blast's victims, the ticks of the fire
it left) and replays each one on the pull's real layout at its start, earlier fires still burning: the carrier
under the current rule, everyone else following its recorded track (and, once more, under the rule too). The
carrier's delay is calibrated on carry time (median, p90); stacks at the drop, blast hits on others and fire ticks on
others and on the carrier are held out. The owner's carries are left out by guid; their fires still burn.

Without a log, the primary check is the brief's own metric: Combustion hits on other members (the blast plus fire
ticks), replayed per recorded cast with the core's random target under the current rule and compared with the pull's
whole-pull totals, as the Death and Decay gate's "random target" check does. A pull can carry that check only if:
- it is a real pull (not a test or instant kill) with Combustions in it;
- its boss cast list is not full (data.BOSS_CAST_CAP): a full list is missing later casts while the members'
  totals cover the whole pull;
- the bots carried the debuff: the owner's carries are his own movement, ended by the RS script's server-side
  removal once he is 35 yd from Halion, and their hits cannot be told apart from the bots' in the totals;
- the raid stood through its casts, so a replayed cast meets the bodies the real one met.
Anything per carry (carry time, stacks at the drop, where it dropped) needs each cast's carrier, which the recorder
does not keep; only a combat log or a recorder change gives it. If no pull carries the primary check, the gate is
BLOCKED (data) and says what would close it.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np

from . import arena as A
from . import halion_arena as H
from . import halion_rules as HR
from .data import BOSS_CAST_CAP, COMBUSTION, EXPLOSION, FIRE, MARK, METEOR, TWILIGHT_REALM

METEOR_CAST = METEOR[0]

FACTOR = 2.0
OWNER_SHARE_MAX = 0.2   # at most this share of a pull's applications on the owner
MIN_RAID_CASTS = 3      # recorded casts with the raid standing that a pull needs
REAL_PULL_S = 30.0      # the first Combustion comes 15-18 s in: anything shorter cannot hold one


def _alive_at(pull: dict, second: float) -> int:
    n = 0
    for track in pull["tracks"].values():
        at = A._at(track, second)
        if at is not None and (at[2] is None or at[2] > 0):
            n += 1
    return n


def scout_pull(pull: dict) -> dict:
    """What one stored pull can measure about Fiery Combustion, and why it cannot carry a check."""
    members = pull["members"]
    bots = {g: m for g, m in members.items() if g != A.OWNER_GUID}
    owner = members.get(A.OWNER_GUID, {})
    apps = sum(m["comb_apps"] for m in members.values())
    bot_apps = sum(m["comb_apps"] for m in bots.values())
    ticks = sum(m["comb_ticks"] for m in members.values())
    bot_ticks = sum(m["comb_ticks"] for m in bots.values())
    duration = (pull["end_ms"] - pull["start_ms"]) / 1000.0
    recorded = list(pull.get("comb_casts", []))
    capped = pull.get("boss_casts", BOSS_CAST_CAP) >= BOSS_CAST_CAP
    alive = {s: _alive_at(pull, s + 0.5) for s in recorded}
    raid_casts = [s for s in recorded if alive[s] >= HR.MIN_ALIVE * pull["size"]]
    seconds = int(duration)
    standing = sum(1 for s in range(0, seconds, 5) if _alive_at(pull, s) >= HR.MIN_ALIVE * pull["size"]) * 5
    comb_deaths = [d for d in pull.get("deaths", []) if d[2] in (COMBUSTION, EXPLOSION, *FIRE)]
    reasons = []
    if duration < REAL_PULL_S or len(members) < pull["size"] / 2 or pull["kind"] == "other":
        reasons.append("test_pull")
    if apps == 0:
        reasons.append("no_combustion")
    if capped and apps > len(recorded):
        reasons.append("cast_list_capped")
    if apps and (owner.get("comb_apps", 0) / apps) > OWNER_SHARE_MAX:
        reasons.append("owner_carried")
    if apps and len(raid_casts) < MIN_RAID_CASTS:
        reasons.append("raid_down_through_casts")
    return {
        "pull": pull["id"], "kind": pull["kind"], "difficulty": pull["difficulty"], "size": pull["size"],
        "outcome": pull["outcome"], "duration_s": round(duration, 1), "members": len(members),
        "boss_casts_recorded": pull.get("boss_casts", 0), "cast_list_full": capped,
        "last_recorded_cast_s": max((s for _, s in pull.get("casts", [])), default=None),
        "combustion_casts_recorded": recorded, "applications": apps, "applications_owner": owner.get("comb_apps", 0),
        "applications_bots": bot_apps, "bot_carriers": sorted(g for g, m in bots.items() if m["comb_apps"]),
        "debuff_ticks": ticks, "debuff_ticks_owner": owner.get("comb_ticks", 0), "debuff_ticks_bots": bot_ticks,
        "mark_casts": sum(m["mark_casts"] for m in members.values()),
        "explosion_hits": sum(m["expl_hits"] for m in members.values()),
        "fire_hits": sum(m["fire_hits"] for m in members.values()), "fire_hits_owner": owner.get("fire_hits", 0),
        "fire_max_stack": max((m["fire_max_stack"] for m in members.values()), default=0),
        "deaths": len(pull.get("deaths", [])), "combustion_deaths": len(comb_deaths),
        "alive_at_recorded_casts": alive, "casts_with_raid_standing": raid_casts,
        "seconds_with_raid_standing": standing, "unusable": reasons}


# Each candidate check, the quantity the stored pulls hold for it, and what replaying it needs.
CANDIDATES = (
    ("hits on others per cast (blast + fire)", "whole-pull explosion and fire hits per member",
     "every cast recorded, bots carrying, the raid standing (random-target replay); per cast: a combat log"),
    ("blast hits on others per drop", "whole-pull 74607 hits per member", "as above"),
    ("fire ticks on others per drop", "whole-pull fire hits per member", "as above"),
    ("debuff ticks per bot carry (carry time)", "per member: applications and 74562 ticks",
     "each carry's cast time and carrier (positions at the cast): a combat log or the recorder's cast target"),
    ("stacks at the drop", "only as 1 + ticks per application, per member",
     "per application: the mark's stack at removal (log doses or the recorder)"),
    ("time in fire", "fire hits only (one a second inside)", "as hits on others"),
    ("deaths to Combustion", "tg_death rows with the killing spell and place", "as hits on others; n is tiny"),
)


def informative_ticks(pulls: list[dict], rule: HR.CurrentRule, runs: int = 64, seed: int = 3) -> dict | None:
    """Not a gate: the current rule's debuff ticks per carry for the pulls' measured bot carriers, at every recorded
    cast with the raid standing (their real cast is mostly unknown), against the measured bot ticks per carry."""
    rows, preds = [], []
    measured_apps = measured_ticks = 0
    for pull in pulls:
        carriers = {g: m for g, m in pull["members"].items() if g != A.OWNER_GUID and m["comb_apps"]}
        if not carriers:
            continue
        measured_apps += sum(m["comb_apps"] for m in carriers.values())
        measured_ticks += sum(m["comb_ticks"] for m in carriers.values())
        for lay in HR.layouts_from_pulls([pull]):
            for g in carriers:
                if g not in lay.guids or not lay.alive[lay.guids.index(g)]:
                    continue
                idx = lay.guids.index(g)
                m, st = HR.evaluate(rule, [lay], runs=runs, seed=seed, casts=1, difficulty=_diff(pull),
                                    targets=np.full((runs, 1), idx), trajectories=True, until_drop=True)
                done = st.landed & ~np.isnan(st.drop_at)
                ticks = float((st.stacks[done] - 1).mean()) if done.any() else None
                rows.append({"cast_s": lay.cast_s, "carrier": "bot", "predicted_ticks": ticks,
                             "measured_ticks": pull["members"][g]["comb_ticks"],
                             "carry_s": m.carry_s})
                if ticks is not None:
                    preds.append(ticks)
    if not rows or not measured_apps:
        return None
    pred = float(np.mean(preds))
    meas = measured_ticks / measured_apps
    return {"note": "informative only, not a gate check: the measured carries' cast times are unknown",
            "measured_bot_carries": measured_apps, "measured_bot_ticks": measured_ticks,
            "measured_ticks_per_carry": round(meas, 3), "predicted_ticks_per_carry": round(pred, 3),
            "ratio": round(pred / meas, 3) if meas else None, "layouts_x_carriers": len(rows),
            "predicted_min_max": [round(min(preds), 3), round(max(preds), 3)] if preds else None}


def _diff(pull: dict) -> str:
    size = "25" if pull["size"] == 25 else "10"
    return size + ("h" if pull["difficulty"] in (2, 3) else "")


# --- the combat-log gate ------------------------------------------------------------------------------------------

MIN_LOG_CARRIES = 3  # bot carries a logged pull needs
LOW_COUNT = 5        # a count check whose measured and simulated totals are both under this is "both near zero"
BLAST_WINDOW_S = 1.0
FIRE_LINK_S = (0.5, 2.5)  # a fire npc's first tick comes a second after its drop (plus a map update)
CALIBRATION_GRID = {"react_extra_s": (0.0, 0.3, 0.6, 1.0, 1.5), "hold_p": (0.0, 0.25, 0.5)}
LOG_CALIBRATION = ("log: carry time, median s", "log: carry time, p90 s")


def _pull_events(pull: dict, log: dict) -> list:
    lo, hi = pull["start_ms"] - 2000, pull["end_ms"] + 2000
    return [[(e[0] - pull["start_ms"]) / 1000.0, *e[1:]] for e in log["events"] if lo <= e[0] <= hi]


def carries_from_log(pull: dict, events: list) -> list[dict]:
    """Every Fiery Combustion carry in a logged pull: its carrier, when it began and ended, the mark's stack at the
    end, how it ended, the blast's victims and the ticks of the fire it left (on others and on the carrier)."""
    carries, open_ = [], {}
    mark = {}
    for s, kind, spell, src, dst, extra in events:
        if spell == COMBUSTION and kind == "AURA_APPLIED" and dst:
            open_[dst] = {"carrier": str(dst), "applied_s": s, "stacks": None, "ticks": 0}
        elif spell == COMBUSTION and kind == "PERIODIC_DAMAGE" and dst in open_:
            open_[dst]["ticks"] += 1
        elif spell == MARK and kind in ("AURA_APPLIED", "AURA_APPLIED_DOSE") and dst:
            mark[dst] = 1 if kind == "AURA_APPLIED" else int(extra)
            if dst in open_:
                open_[dst]["stacks"] = mark[dst]
        elif spell == COMBUSTION and kind == "AURA_REMOVED" and dst in open_:
            c = open_.pop(dst)
            c["removed_s"] = s
            c["stacks"] = c["stacks"] or 1 + c["ticks"]
            carries.append(c)
    dispels = [(s, dst) for s, kind, spell, src, dst, extra in events
               if kind == "DISPEL" and extra in (COMBUSTION, MARK)]
    fires: dict[int, list] = {}
    for s, kind, spell, src, dst, extra in events:
        if spell in FIRE and kind in ("DAMAGE", "MISSED") and src < 0:
            fires.setdefault(src, []).append((s, dst))
    linked = {}
    for npc, ticks in sorted(fires.items(), key=lambda kv: kv[1][0][0]):
        first = ticks[0][0]
        best = [c for i, c in enumerate(carries) if i not in linked.values()
                and FIRE_LINK_S[0] <= first - c["removed_s"] <= FIRE_LINK_S[1]]
        if best:
            c = min(best, key=lambda c: first - c["removed_s"])
            linked[npc] = carries.index(c)
    for i, c in enumerate(carries):
        g = int(c["carrier"])
        c["owner"] = c["carrier"] == A.OWNER_GUID
        c["dispelled"] = any(dst == g and abs(s - c["removed_s"]) <= 0.3 for s, dst in dispels)
        c["how"] = "dispel" if c["dispelled"] else ("expiry" if c["removed_s"] - c["applied_s"] >= DOT_EXPIRY_S
                                                     else "removed")
        c["blast_victims"] = sorted({str(dst) for s, kind, spell, src, dst, extra in events
                                     if spell == EXPLOSION and kind in ("DAMAGE", "MISSED") and src == g and dst
                                     and dst != g and -0.05 <= s - c["removed_s"] <= BLAST_WINDOW_S})
        ticks = [t for npc, j in linked.items() if j == i for t in fires[npc]]
        c["fire_self"] = sum(1 for s, dst in ticks if dst == g)
        c["fire_other"] = sum(1 for s, dst in ticks if dst and dst != g)
        c["fire_linked"] = any(j == i for j in linked.values())
    return carries


DOT_EXPIRY_S = 29.5


def realm_at(events: list):
    """guid -> list of (from, to) seconds in the twilight realm."""
    spans, since = {}, {}
    for s, kind, spell, src, dst, extra in events:
        if spell != TWILIGHT_REALM or not dst:
            continue
        if kind == "AURA_APPLIED":
            since[dst] = s
        elif kind == "AURA_REMOVED":
            spans.setdefault(str(dst), []).append((since.pop(dst, -1e9), s))
    for dst, s in since.items():
        spans.setdefault(str(dst), []).append((s, 1e9))
    return spans


def parity_at(pull: dict, events: list, second: float) -> int | None:
    """The RS meteor ping-pong's parity at `second`: meteors whose target stood away from the tank spot flip it.
    None when a meteor's target is not in the log (the cast line names none)."""
    n = 0
    for s, kind, spell, src, dst, extra in events:
        if spell != METEOR_CAST or kind != "CAST_SUCCESS" or s >= second:
            continue
        track = pull["tracks"].get(str(dst)) if dst else None
        at = A._at(track, s) if track else None
        if at is None:
            return None
        x, y = at[0] - H.HOME[0], at[1] - H.HOME[1]
        n += np.hypot(x - H.TANK_SPOT[0], y - H.TANK_SPOT[1]) > H.TANK_METEOR_YD
    return n % 2


def _track_arrays(pull: dict, guids: list, start: float, steps: int, dt: float, n: int = A.MAX_AGENTS):
    """Positions (T, n, 2) yards from Halion's home and presence (T, n) of these members from `start` on (slots
    past the members stand far away, absent)."""
    t = start + dt * np.arange(steps + 1)
    pos = np.full((len(t), n, 2), 1000.0)
    alive = np.zeros((len(t), n), dtype=bool)
    for j, g in enumerate(guids):
        tr = np.asarray(pull["tracks"].get(g, []), dtype=float) if pull["tracks"].get(g) else None
        if tr is None or not len(tr):
            continue
        pos[:, j, 0] = np.interp(t, tr[:, 0], tr[:, 1]) - H.HOME[0]
        pos[:, j, 1] = np.interp(t, tr[:, 0], tr[:, 2]) - H.HOME[1]
        hp = np.where(np.isnan(tr[:, 3]), 100.0, tr[:, 3])
        alive[:, j] = (np.interp(t, tr[:, 0], hp) > 0) & (t >= tr[0, 0] - 1) & (t <= tr[-1, 0] + 1)
    return pos, alive


def replay_carries(rule, pull: dict, carries: list[dict], events: list, *, runs: int = 32, seed: int = 11,
                   crowd: str = "tracks", dt: float = H.DT, until_drop: bool = False) -> list[dict]:
    """Replay each bot carry on the pull's real layout at its start, the earlier fires still burning: the carrier
    under `rule`, everyone else either following its recorded track (`crowd="tracks"`: the carrier's choices against
    the real raid) or under `rule` too (`crowd="rule"`). Returns per carry the simulated means over `runs`;
    `until_drop` stops each replay once every run has dropped (enough for carry time and stacks)."""
    diff = _diff(pull)
    realms = realm_at(events)
    rows = []
    for c in carries:
        if c["owner"]:
            continue
        lay = A.layout_at(pull, c["applied_s"])
        if lay is None or c["carrier"] not in lay.guids:
            continue
        lay = HR.to_local(lay).padded()
        guids = lay.guids
        prior = [p for p in carries if p is not c and c["applied_s"] - H.FIRE_LIFE < p["removed_s"] <= c["applied_s"]]
        par = parity_at(pull, events, c["applied_s"])
        rows.append((c, lay, guids, prior, par))
    if not rows:
        return []
    kmax = 1 + max(len(r[3]) for r in rows)
    out = []
    rng = np.random.default_rng(seed)
    for c, lay, guids, prior, par in rows:
        b = runs
        pos = np.repeat(lay.pos[None], b, 0)
        role = np.repeat(lay.role[None], b, 0)
        alive = np.repeat(lay.alive[None], b, 0)
        bot = np.repeat(lay.bot[None], b, 0)
        tanks = np.flatnonzero((lay.role == 0) & lay.alive)
        tank = tanks[np.argmin(np.hypot(*(lay.pos[tanks] - np.asarray(H.TANK_SPOT)).T))] if len(tanks) else 0
        ep = H.draw_episode(rng, role, alive, bot, casts=kmax, meteors=False, tank=np.full(b, tank))
        ep.target[:, 0] = guids.index(c["carrier"])
        ep.parity0 = np.full(b, par) if par is not None else np.arange(b) % 2
        st = H.new_state(pos, role, alive, bot, ep, diff, t0=0.0)
        n = len(lay.role)
        twi = np.zeros(n, dtype=bool)
        twi[:len(guids)] = [any(a <= c["applied_s"] < z for a, z in realms.get(g, [])) for g in guids]
        st.twilight = np.repeat(twi[None], b, 0)
        for j, p in enumerate(prior, start=1):
            track = pull["tracks"].get(p["carrier"])
            at = A._at(track, p["removed_s"]) if track else None
            if at is None:
                continue
            mask = np.zeros((b, kmax), dtype=bool)
            mask[:, j] = True
            if p["carrier"] in guids:
                ep.target[:, j] = guids.index(p["carrier"])
            center = np.zeros((b, kmax, 2))
            center[:, j] = (at[0] - H.HOME[0], at[1] - H.HOME[1])
            H.seed_fires(st, mask, center, np.full((b, kmax), p["stacks"]),
                         np.full((b, kmax), p["removed_s"] - c["applied_s"]))
        steps = int(np.ceil(H.stop_time(st) / dt)) + 1
        if crowd == "tracks":
            tpos, talive = _track_arrays(pull, guids, c["applied_s"], steps, dt, n)
            free = np.ones(n, dtype=bool)
            free[guids.index(c["carrier"])] = False
            st.free = np.repeat(free[None], b, 0) & np.repeat(lay.alive[None] | talive.any(0)[None], b, 0)
            st.lethal = False
        view = HR.make_view(st, dt)
        if hasattr(rule, "reset"):
            rule.reset(view, np.random.default_rng(rng.integers(1 << 62)), ep)
        i = 0
        stop = H.stop_time(st)
        while st.t < stop - 1e-9:
            view = HR.make_view(st, dt)
            vel, drop = rule(view)
            if crowd == "tracks":
                nxt = tpos[min(i + 1, len(tpos) - 1)][None]
                vel = np.where(st.free[..., None], (nxt - st.pos) / dt, vel)
                st.alive = np.where(st.free, talive[min(i, len(talive) - 1)][None], st.alive)
            H.advance(st, np.asarray(vel, dtype=float), drop, dt)
            i += 1
            if until_drop and not np.isnan(st.drop_at[:, 0]).any():
                break
        done = ~np.isnan(st.drop_at[:, 0])
        spot = np.where(st.parity[:, None] == 0, np.asarray(H.SPOT_A), np.asarray(H.SPOT_B))
        drop_d = np.hypot(*(st.patch_c[:, 0] - spot).T)
        out.append({"carrier": c["carrier"], "applied_s": c["applied_s"],
                    "carry_s": st.drop_at[done, 0].tolist(),
                    "stacks": float(st.stacks[done, 0].mean()) if done.any() else None,
                    "blast": float(st.expl_hits[:, 0].mean()), "fire_other": float(st.fire_hits_other[:, 0].mean()),
                    "fire_self": float(st.fire_hits_self[:, 0].mean()),
                    "drop_dist": float(np.median(drop_d[done])) if done.any() else None,
                    "parity_known": par is not None})
    return out


def _measured_drop_dist(pull: dict, events: list, c: dict) -> float | None:
    at = A._at(pull["tracks"].get(c["carrier"], []), c["removed_s"]) if pull["tracks"].get(c["carrier"]) else None
    par = parity_at(pull, events, c["applied_s"])
    if at is None or par is None:
        return None
    spot = np.asarray(H.SPOT_A if par == 0 else H.SPOT_B)
    return float(np.hypot(at[0] - H.HOME[0] - spot[0], at[1] - H.HOME[1] - spot[1]))


def _check(name: str, sim, obs, role: str, count: bool = False) -> dict:
    r = None if sim is None or not obs else sim / obs
    low = count and obs is not None and sim is not None and obs < LOW_COUNT and sim < LOW_COUNT
    within = low or (r is not None and 1 / FACTOR <= r <= FACTOR)
    return {"role": role, "simulated": None if sim is None else round(float(sim), 3), "measured": obs,
            "ratio": None if r is None else round(float(r), 3), "within": bool(within), "low_count": bool(low)}


def _carry_stats(sim: list[dict]):
    times = [t for r in sim for t in r["carry_s"]]
    return (float(np.median(times)) if times else None, float(np.quantile(times, 0.9)) if times else None)


def calibrate_log(pull: dict, carries: list[dict], events: list, runs: int = 16, log=print) -> dict:
    """Fit the carrier's delay (react_extra_s, hold_p) to the logged bots' carry times (median and p90)."""
    bots = [c for c in carries if not c["owner"]]
    times = [c["removed_s"] - c["applied_s"] for c in bots]
    obs_med, obs_p90 = float(np.median(times)), float(np.quantile(times, 0.9))
    table = []
    for extra in CALIBRATION_GRID["react_extra_s"]:
        for hold in CALIBRATION_GRID["hold_p"]:
            rule = HR.CurrentRule(react_extra_s=extra, hold_p=hold)
            sim = replay_carries(rule, pull, carries, events, runs=runs, crowd="tracks", until_drop=True)
            med, p90 = _carry_stats(sim)
            loss = sum(np.log(max(a or 1e-3, 1e-3) / max(b, 1e-3)) ** 2 for a, b in ((med, obs_med), (p90, obs_p90)))
            table.append({"react_extra_s": extra, "hold_p": hold, "carry_median": med, "carry_p90": p90,
                          "loss": round(float(loss), 4)})
            log(f"calibrate halion extra={extra} hold={hold} loss={loss:.3f} median={med} p90={p90}")
    best = min(table, key=lambda r: r["loss"])
    return {"best": best, "observed": {"carry_median": obs_med, "carry_p90": obs_p90, "carries": len(bots)},
            "table": table, "near_best": sum(1 for r in table if r["loss"] < 0.05)}


def log_gate(pull: dict, carries: list[dict], events: list, runs: int = 64, log=print) -> dict:
    """Calibrate the carrier's delay on carry time, then every other logged quantity held out."""
    cal = calibrate_log(pull, carries, events, runs=max(runs // 4, 8), log=log)
    rule = HR.CurrentRule(react_extra_s=cal["best"]["react_extra_s"], hold_p=cal["best"]["hold_p"])
    bots = [c for c in carries if not c["owner"]]
    sim = replay_carries(rule, pull, carries, events, runs=runs, crowd="tracks")
    full = replay_carries(rule, pull, carries, events, runs=runs, crowd="rule")
    replayed = {(r["carrier"], r["applied_s"]) for r in sim}
    meas = [c for c in bots if (c["carrier"], c["applied_s"]) in replayed]
    times = [c["removed_s"] - c["applied_s"] for c in meas]
    med, p90 = _carry_stats(sim)
    checks = {
        "log: carry time, median s": _check("", med, float(np.median(times)), "calibration"),
        "log: carry time, p90 s": _check("", p90, float(np.quantile(times, 0.9)), "calibration"),
        "log: stacks at the drop, mean": _check("", np.mean([r["stacks"] for r in sim if r["stacks"] is not None]),
                                                float(np.mean([c["stacks"] for c in meas])), "held-out"),
        "log: blast hits on others, total": _check("", sum(r["blast"] for r in sim),
                                                   sum(len(c["blast_victims"]) for c in meas), "held-out", True),
        "log: fire ticks on others, total": _check("", sum(r["fire_other"] for r in sim),
                                                   sum(c["fire_other"] for c in meas), "held-out", True),
        "log: fire ticks on the carrier, total": _check("", sum(r["fire_self"] for r in sim),
                                                        sum(c["fire_self"] for c in meas), "held-out", True),
        "log: fire ticks on others, total (whole raid under the rule)": _check(
            "", sum(r["fire_other"] for r in full), sum(c["fire_other"] for c in meas), "held-out", True),
    }
    dists = [d for d in (_measured_drop_dist(pull, events, c) for c in meas) if d is not None]
    sim_d = [r["drop_dist"] for r in sim if r["drop_dist"] is not None and r["parity_known"]]
    informative = {
        "drop distance from the RS spot in use, median yd": {"simulated": float(np.median(sim_d)) if sim_d else None,
                                                             "measured": float(np.median(dists)) if dists else None,
                                                             "note": "the measured place is a 1 Hz track read at the "
                                                                     "removal second"},
        "dispels of Combustion": sum(1 for c in carries if c["dispelled"]),
        "carries by how": {h: sum(1 for c in carries if c["how"] == h) for h in ("removed", "dispel", "expiry")},
        "owner carries (left out)": sum(1 for c in carries if c["owner"]),
        "fires linked to their drop": sum(1 for c in carries if c["fire_linked"]),
        "log vs tg totals": _consistency(pull, events)}
    passed = all(c["within"] for c in checks.values())
    return {"pull": pull["id"], "carries": len(meas), "calibration": cal, "rule": rule.params(), "checks": checks,
            "informative": informative, "passed": passed, "per_carry_measured": [
                {k: c[k] for k in ("carrier", "applied_s", "removed_s", "stacks", "how", "fire_other", "fire_self")}
                | {"blast": len(c["blast_victims"])} for c in meas], "per_carry_simulated": sim}


def _consistency(pull: dict, events: list) -> dict:
    """The log's own totals beside the recorder's for the same pull: applications, debuff ticks, blasts, fire."""
    log = {"applications": 0, "debuff_ticks": 0, "explosion_hits": 0, "fire_hits": 0}
    for s, kind, spell, src, dst, extra in events:
        if not dst:
            continue
        if spell == COMBUSTION and kind == "AURA_APPLIED":
            log["applications"] += 1
        elif spell == COMBUSTION and kind == "PERIODIC_DAMAGE":
            log["debuff_ticks"] += 1
        elif spell == EXPLOSION and kind in ("DAMAGE", "MISSED"):
            log["explosion_hits"] += 1
        elif spell in FIRE and kind in ("DAMAGE", "MISSED"):
            log["fire_hits"] += 1
    m = pull["members"].values()
    tg = {"applications": sum(v["comb_apps"] for v in m), "debuff_ticks": sum(v["comb_ticks"] for v in m),
          "explosion_hits": sum(v["expl_hits"] for v in m), "fire_hits": sum(v["fire_hits"] for v in m)}
    return {"log": log, "tg": tg}


def load_log(data_dir: Path) -> dict | None:
    import json
    path = Path(data_dir) / "log_halion.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def gate(data_dir: Path, rule: HR.CurrentRule | None = None, runs: int = 64, log=print) -> dict:
    """Scout every stored pull; gate on a logged pull when the combat log covers one with enough bot carries, else on
    tg-only pulls that can carry the random-target replay, else BLOCKED (data)."""
    pulls = HR.load_pulls(data_dir)
    rule = rule or HR.CurrentRule()
    scouted = [scout_pull(p) for p in pulls]
    out = {"rule": rule.params(), "pulls": scouted, "candidates": [{"check": c, "stored": q, "needs": n}
                                                                   for c, q, n in CANDIDATES], "checks": {}}
    clog = load_log(data_dir)
    logged = []
    if clog:
        for p in pulls:
            ev = _pull_events(p, clog)
            carries = carries_from_log(p, ev)
            if sum(1 for c in carries if not c["owner"]) >= MIN_LOG_CARRIES:
                logged.append((p, carries, ev))
        out["log_pulls"] = [{"pull": p["id"], "carries": len(c), "bot_carries": sum(1 for x in c if not x["owner"])}
                            for p, c, _ in logged]
    if logged:
        results = [log_gate(p, c, ev, runs=runs, log=log) for p, c, ev in logged]
        out["log_gate"] = results
        for res in results:
            for name, chk in res["checks"].items():
                out["checks"][f"{name} [{res['pull']}]"] = chk
        out["usable_pulls"] = [r["pull"] for r in results]
        out["passed"] = all(r["passed"] for r in results)
        out["status"] = "PASSED" if out["passed"] else "FAILED (kill: fidelity)"
        return out
    usable = [p for p, s in zip(pulls, scouted) if not s["unusable"]]
    out["usable_pulls"] = [p["id"] for p in usable]
    if not usable:
        out.update({"status": "BLOCKED (data)", "passed": False,
                    "why": "no stored Halion pull can carry the primary check (hits on others per cast), and no "
                           "combat log covers one with enough bot carries",
                    "informative": informative_ticks(pulls, rule, runs=runs), "missing": MISSING})
        return out
    checks = {}
    for pull in usable:  # the random-target replay of every recorded cast
        lays = HR.layouts_from_pulls([pull], min_alive=0.0)
        if not lays:
            continue
        m = HR.evaluate(rule, lays, runs=runs, seed=5, casts=1, difficulty=_diff(pull))
        measured = sum(v["expl_hits"] + v["fire_hits"] for v in pull["members"].values())
        checks[f"tg {pull['id']}: hits on others (random target)"] = _check(
            "", m.hits_other_per_cast * len(lays), measured, "held-out", True)
    out["checks"] = checks
    out["passed"] = bool(checks) and all(c["within"] for c in checks.values())
    out["status"] = "PASSED" if out["passed"] else "FAILED (kill: fidelity)"
    return out


MISSING = [
    {"source": "his /combatlog of a Halion pull (the PM asks him)",
     "gives": "per carry: who and when (74562 applied/removed), the mark's stack at the drop (74567 doses), the "
              "blast's victims (74607), every fire tick per body (74630/75882/75883/75884), dispels, deaths; the "
              "drop place from tg_track at the removal second",
     "ask": "a pull of Halion's phase 1 (or 3) on this server, recorded with /combatlog and its tg pull, in which "
            "the raid lives through at least six Combustions carried by bots (his own carries are left out by "
            "guid); 25H or 25N",
     "ready": "data.parse_log_halion reads it (`extract --arena halion --log <file>`)"},
    {"source": "a recorder change (per-mechanic slots, already queued)",
     "gives": "watched boss spells get their own slots so Tail Lash and Flame Breath (every 10-12 s each) cannot "
              "starve Fiery Combustion (every 25 s); each cast keeps its target (CreatureCast has it, "
              "TrackCast drops it); per member, each watched debuff's applied and removed second and the mark's "
              "stack at removal (the mark is self-cast, so today it counts only as the member's cast)",
     "then": "tg pulls alone gate carry time, stacks at the drop and the drop place"},
    {"source": "a dojo Ruby Sanctum fixture (proposal; not written, not run)",
     "gives": "controlled carries: a raid-acceptance scenario after the Lich King Defile probe's pattern, the real "
              "Halion encounter and the stock RS strategy on fixture bots, recording each carrier's path, removal, "
              "stacks, blast victims and fire ticks; the dojo has no Ruby Sanctum target today",
     "cost": "native and dojo build work, run only while the owner is offline"},
]
