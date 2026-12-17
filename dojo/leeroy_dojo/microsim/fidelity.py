"""The fidelity gate: does the current-rule model reproduce what the bots really did, within 2x?

Two references, both local data written by `data.extract`:
- a combat log of a raid: its Death and Decay at the millisecond (who stood in it, every aura change and
  tick), replayed on the members' tracked positions at that moment with the log's own clocks;
- the stored `tg_` Deathwhisper pulls (his raids and offline raids): Death and Decay hits per member, replayed per
  cast on the members' positions at the cast.

A pull whose recorded boss cast list is full (data.BOSS_CAST_CAP) is missing its later Death and Decay casts while
its members' totals cover the whole pull, so it is left out of every tg check and of the calibration.

Where the effect landed is not stored. For the log it is found from who held the aura at the landing; for a tg pull,
per cast, it is the member position whose circle best explains the hits the members took over the pull (their
1 Hz tracks inside it, a second at a time). Both are reported conditional on those centres and, as a check that
does not use them, over the core's random target.
"""

from __future__ import annotations

import itertools
import json
import math
from dataclasses import dataclass, replace
from pathlib import Path

import numpy as np

from . import arena as A
from . import rules as R
from .data import BOSS_CAST_CAP

FACTOR = 2.0  # the gate: simulated and measured within 2x
LOG_UPDATE_GAP_S = 0.65  # target-map updates in a raid log come 0.55-0.70 s apart
# Offline raids answer every cast like his raids do: the responder logs a response for each one. An earlier fit of a
# per-cast response rate (0.5) only absorbed pulls whose boss cast list was full (data.BOSS_CAST_CAP).
OFFLINE_RESPOND_P = 1.0
MIN_ROLE_STAYS = 2  # a per-role check needs at least this many measured stays


def _clusters(times: list[float], gap: float = 0.08) -> list[float]:
    out: list[float] = []
    for t in sorted(times):
        if not out or t - out[-1] > gap:
            out.append(t)
    return out


@dataclass
class LogCast:
    layout: A.Layout
    center: np.ndarray
    updates: list[float]
    ticks: list[float]
    end: float
    hits: dict           # guid -> ticks
    stays: list[float]   # applied -> removed, bots
    stay_roles: list[int]
    hit_to_exit: list[float]
    inside_at_landing: list[str]


def load_annotated(data_dir: Path) -> list[dict]:
    """The stored pulls, with each logged cast's exact second (`dnd_exact`) where the combat log covers it."""
    pulls = A.load_pulls(data_dir)
    path = Path(data_dir) / "log_dnd.json"
    if path.exists():
        for cast in json.loads(path.read_text(encoding="utf-8"))["casts"]:
            for pull in pulls:
                if pull["start_ms"] - 2000 <= cast["ms"] <= pull["end_ms"] + 2000:
                    s = (cast["ms"] - pull["start_ms"]) / 1000.0
                    floor = min(pull["dnd_casts"], key=lambda c: abs(c + 0.5 - s), default=None)
                    if floor is not None and abs(floor + 0.5 - s) <= 1.0:
                        pull.setdefault("dnd_exact", {})[str(floor)] = s
    return pulls


def full_ticks(observed: list[float]) -> list[float]:
    """All TICKS ticks of a logged cast: those the log shows, and those it cannot (nobody was inside, so no damage
    line), placed at the shown ticks' own phase. The effect lasts its full duration however early everyone leaves."""
    if not observed:
        raise ValueError("no tick in the log: the cast's clock cannot be established")
    first, later = (observed[0], observed[1:]) if observed[0] < 0.5 else (0.2, observed)
    offsets = [t - round(t) for t in later if t >= 0.5]
    phase = float(np.median(offsets)) if offsets else 0.0
    out = [first]
    for k in range(1, A.TICKS):
        near = [t for t in later if abs(t - (k + phase)) < 0.4]
        out.append(near[0] if near else k + phase)
    return out


def log_cast(data_dir: Path) -> LogCast:
    """The logged Death and Decay, aligned with its pull's tracks (the log and tg_ share this machine's clock)."""
    log = json.loads((Path(data_dir) / "log_dnd.json").read_text(encoding="utf-8"))
    pulls = A.load_pulls(data_dir)
    cast = log["casts"][0]
    t0 = cast["ms"]
    pull = next(p for p in pulls if p["start_ms"] - 2000 <= t0 <= p["end_ms"] + 2000)
    layout = A.layout_at(pull, (t0 - pull["start_ms"]) / 1000.0)
    layout.at_s = (t0 - pull["start_ms"]) / 1000.0
    ev = [(round((ms - t0) / 1000.0, 3), kind, str(guid)) for ms, kind, guid in cast["events"]]
    # players only: creatures' aura lines also come from spawns and revives (the cult's Dark Martyrdom), off the clock
    changes = [t for t, k, g in ev if k in ("AURA_APPLIED", "AURA_REMOVED") and g != "0"]
    updates = _clusters([0.0] + [t for t in changes if t > 0.15])
    # fill a gap the log did not show (no body changed side) with the 500 ms timer's own spacing
    filled = [updates[0]]
    for u in updates[1:]:
        gap = u - filled[-1]
        if gap > 0.95:
            parts = max(1, round(gap / LOG_UPDATE_GAP_S))
            base = filled[-1]
            filled.extend([base + gap * k / parts for k in range(1, parts)])
        filled.append(u)
    ticks = full_ticks(_clusters([t for t, k, g in ev if k.startswith("PERIODIC")]))
    # the effect lives its whole duration; the last logged line may be an early exit
    end = max(A.DURATION, ticks[-1], max(t for t, k, g in ev)) + 0.005
    while filled[-1] + LOG_UPDATE_GAP_S < end - A.MAX_STEP_S:  # past the last change, the same timer runs on
        filled.append(filled[-1] + LOG_UPDATE_GAP_S)
    role = {g: int(r) for g, r in zip(layout.guids, layout.role)}
    hits, stays, stay_roles, h2e, opened, first = {}, [], [], [], {}, {}
    for t, k, g in ev:
        if g == "0" or g == A.OWNER_GUID or g not in role:
            continue
        if k == "AURA_APPLIED":
            opened[g] = t
        elif k == "AURA_REMOVED" and g in opened:
            stays.append(t - opened.pop(g))
            stay_roles.append(role[g])
            if g in first:
                h2e.append(t - first.pop(g))
        elif k.startswith("PERIODIC"):
            hits[g] = hits.get(g, 0) + 1
            first.setdefault(g, t)
    landing = sorted({g for t, k, g in ev if k == "AURA_APPLIED" and t <= 0.15 and g in role})
    center = find_center(layout, landing)
    return LogCast(layout, center, filled[:-1] if filled[-1] >= end else filled, ticks, end, hits, stays,
                   stay_roles, h2e, landing)


def find_center(layout: A.Layout, inside_guids: list[str], step: float = 0.25) -> np.ndarray:
    """The landing point that puts exactly these members within reach: the middle of the best-fitting grid points."""
    idx = [layout.guids.index(g) for g in inside_guids]
    out = [i for i in range(len(layout.guids)) if i not in idx and layout.alive[i]]
    pts = layout.pos[idx]
    xs = np.arange(pts[:, 0].min() - A.R_EFF, pts[:, 0].max() + A.R_EFF, step)
    ys = np.arange(pts[:, 1].min() - A.R_EFF, pts[:, 1].max() + A.R_EFF, step)
    gx, gy = np.meshgrid(xs, ys)
    g = np.stack([gx.ravel(), gy.ravel()], 1)
    d_in = np.hypot(*(g[:, None, :] - pts[None]).transpose(2, 0, 1))
    d_out = np.hypot(*(g[:, None, :] - layout.pos[out][None]).transpose(2, 0, 1))
    loss = np.maximum(0, d_in - A.R_EFF).sum(1) + np.maximum(0, A.R_EFF - d_out).sum(1)
    best = g[loss <= loss.min() + 1e-9]
    return best.mean(0)


def reconstruct_centers(pull: dict, layouts: list[A.Layout]) -> list[np.ndarray]:
    """Per cast, the member position whose circle best explains the pull's per-member hits (coordinate descent)."""
    members = [g for g in pull["members"] if g in pull["tracks"] and g != A.OWNER_GUID]
    observed = {g: pull["members"][g]["dnd_hits"] for g in members}
    options = []
    for lay in layouts:
        opts = []
        for j in np.flatnonzero(lay.alive):
            c = lay.pos[j]
            occ = {}
            for g in members:
                n = 0  # the landing tick, then one a second while the 1 Hz track stays inside
                for k in range(0, A.TICKS):
                    at = A._at(pull["tracks"][g], lay.at_s + k)
                    if at and (at[2] is None or at[2] > 0) and math.hypot(at[0] - c[0], at[1] - c[1]) < A.R_EFF:
                        n += 1
                occ[g] = n
            opts.append((c, occ))
        options.append(opts)
    choice = [0] * len(options)

    def loss(ch):
        tot = {g: 0 for g in members}
        for ci, oi in enumerate(ch):
            for g, n in options[ci][oi][1].items():
                tot[g] += n
        return sum(abs(tot[g] - observed[g]) for g in members)

    best = loss(choice)
    for _ in range(6):
        improved = False
        for ci in range(len(options)):
            for oi in range(len(options[ci])):
                trial = list(choice)
                trial[ci] = oi
                v = loss(trial)
                if v < best:
                    best, choice, improved = v, trial, True
        if not improved:
            break
    return [options[ci][oi][0] for ci, oi in enumerate(choice)]


def capped(pull: dict) -> bool:
    """The recorder kept as many boss casts as it can: later casts are missing from this pull."""
    return pull.get("boss_casts", BOSS_CAST_CAP) >= BOSS_CAST_CAP


def usable(pulls: list[dict]) -> tuple[list[dict], list[dict]]:
    """(pulls the tg checks may use, pulls left out because their cast list is full)."""
    keep = [p for p in pulls if p["dnd_casts"] and not capped(p)]
    return keep, [p for p in pulls if p["dnd_casts"] and capped(p)]


def replay_log(rule: R.CurrentRule, lc: LogCast, runs: int = 256, seed: int = 1) -> dict:
    rng = np.random.default_rng(seed)
    lay = lc.layout.padded()
    clocks = A.fixed_clocks(lc.updates, lc.ticks, lc.end, runs)
    centers = np.tile(lc.center, (runs, 1))
    st = R.run_batch(replace(rule), [lay] * runs, centers, clocks, rng)
    bots = lay.bot & lay.alive
    # bots only, as the log's measured stays are: the owner's simulated stays never enter a statistic
    is_bot = np.tile(bots, runs)
    stays = [x for x, b in zip(st.stays, st.stay_bodies) if is_bot[b]]
    roles = [r for r, b in zip(st.stay_roles, st.stay_bodies) if is_bot[b]]
    h2e = [x for x, b in zip(st.hit_to_exit, st.hit_to_exit_bodies) if is_bot[b]]
    return {"hits": float((st.hits * bots).sum() / runs), "hit_members": float(((st.hits > 0) & bots).sum() / runs),
            "stays_per_run": len(stays) / runs, "stay_median": float(np.median(stays)) if stays else None,
            "stay_p10": float(np.quantile(stays, .1)) if stays else None,
            "stay_p90": float(np.quantile(stays, .9)) if stays else None,
            "hit_to_exit_median": float(np.median(h2e)) if h2e else None,
            "by_role_stay_median": {A.ROLES[i]: round(float(np.median([x for x, r in zip(stays, roles) if r == i])), 3)
                                    for i in range(4) if any(r == i for r in roles)}}


def replay_pulls(rule: R.CurrentRule, pulls: list[dict], *, conditional: bool, runs: int = 128, seed: int = 2,
                 centers: dict | None = None) -> list[dict]:
    """Predicted Death and Decay hits and stays per pull (bots only) against the stored ones."""
    rng = np.random.default_rng(seed)
    out = []
    for pull in pulls:
        lays = A.layouts_from_pulls([pull])
        if not lays:
            continue
        rule_k = replace(rule, respond_p=OFFLINE_RESPOND_P) if pull["kind"] == "offline" else rule
        batch = [lay.padded() for lay in lays for _ in range(runs)]
        if conditional:
            cen, tgt = np.repeat(np.asarray(centers[pull["id"] + str(pull["start_ms"])]), runs, axis=0), None
        else:
            cen, tgt = None, A.random_targets(rng, batch)
        clocks = A.sample_clocks(rng, len(batch))
        st = R.run_batch(rule_k, batch, cen, clocks, np.random.default_rng(rng.integers(1 << 62)), targets=tgt)
        bots = np.stack([b.bot & b.alive for b in batch])
        members = {g: m for g, m in pull["members"].items() if g != A.OWNER_GUID}
        obs = float(sum(m["dnd_hits"] for m in members.values()))
        obs_stays = float(sum(m.get("dnd_stays", 0) for m in members.values()))
        pred = float((st.hits * bots).sum() / runs)
        pred_stays = float((st.entries * bots).sum() / runs)
        out.append({"pull": pull["id"], "start_ms": pull["start_ms"], "kind": pull["kind"], "size": pull["size"],
                    "casts": len(lays), "observed": obs, "simulated": round(pred, 2),
                    "ratio": round(pred / obs, 3) if obs else None,
                    "observed_stays": obs_stays, "simulated_stays": round(pred_stays, 2),
                    "hit_members_sim": round(float(((st.hits > 0) & bots).sum() / runs / len(lays)), 2)})
    return out


def all_centers(pulls: list[dict], known: dict | None = None) -> dict:
    """Per pull, per cast, where the effect landed: the log's own centre where known, else reconstructed."""
    out = {}
    for p in pulls:
        lays = A.layouts_from_pulls([p])
        if not lays:
            continue
        key = p["id"] + str(p["start_ms"])
        cs = reconstruct_centers(p, lays)
        for i, lay in enumerate(lays):
            if known and (key, lay.cast_s) in known:
                cs[i] = known[(key, lay.cast_s)]
        out[key] = cs
    return out


def known_centers(pulls: list[dict], lc: "LogCast") -> dict:
    """The log's centre, keyed by its pull and cast second."""
    key = lc.layout.pull.replace("@", "")
    for p in pulls:
        if p["id"] + str(p["start_ms"]) == key:
            for floor, s in p.get("dnd_exact", {}).items():
                if abs(s - lc.layout.at_s) < 1e-6:
                    return {(key, int(floor)): lc.center}
    return {}


def _ratio(sim, obs):
    return None if sim is None or not obs else sim / obs


# Which checks the calibration fitted (its loss terms) and which it never saw. The gate passes only when every one,
# fitted or held out, is within FACTOR (registered before the fix-round rerun).
CALIBRATION = ("log: bot hits", "log: time inside, median s", "log: time inside, p90 s", "tg his: hits (cast centres)")


def gate(rule: R.CurrentRule, data_dir: Path, *, runs: int = 256, centers: dict | None = None) -> dict:
    """Every fidelity number, each labelled `calibration` or `held-out`, and the verdict."""
    all_pulls = load_annotated(data_dir)
    pulls, dropped = usable(all_pulls)
    lc = log_cast(data_dir)
    centers = centers or all_centers(pulls, known_centers(pulls, lc))
    log_obs = {"hits": float(sum(lc.hits.values())), "hit_members": float(len(lc.hits)),
               "stay_median": float(np.median(lc.stays)), "stay_p10": float(np.quantile(lc.stays, .1)),
               "stay_p90": float(np.quantile(lc.stays, .9)), "hit_to_exit_median": float(np.median(lc.hit_to_exit)),
               "stays": len(lc.stays)}
    log_sim = replay_log(rule, lc, runs=runs)
    cond = replay_pulls(rule, pulls, conditional=True, runs=max(runs // 2, 16), centers=centers)
    marg = replay_pulls(rule, pulls, conditional=False, runs=max(runs // 2, 16))
    checks = {}

    def add(name, sim, obs):
        r = _ratio(sim, obs)
        checks[name] = {"role": "calibration" if name in CALIBRATION else "held-out",
                        "simulated": None if sim is None else round(sim, 3), "measured": obs,
                        "ratio": None if r is None else round(r, 3),
                        "within": r is not None and 1 / FACTOR <= r <= FACTOR}

    add("log: bot hits", log_sim["hits"], log_obs["hits"])
    add("log: time inside, median s", log_sim["stay_median"], log_obs["stay_median"])
    add("log: time inside, p90 s", log_sim["stay_p90"], log_obs["stay_p90"])
    add("log: time inside, p10 s", log_sim["stay_p10"], log_obs["stay_p10"])
    add("log: first tick to exit, median s", log_sim["hit_to_exit_median"], log_obs["hit_to_exit_median"])
    add("log: members hit", log_sim["hit_members"], log_obs["hit_members"])
    for i, role in enumerate(A.ROLES):
        measured = [x for x, r in zip(lc.stays, lc.stay_roles) if r == i]
        if len(measured) >= MIN_ROLE_STAYS:
            add(f"log: time inside, median s, {role}", log_sim["by_role_stay_median"].get(role),
                float(np.median(measured)))
    for kind in ("his", "offline"):
        for label, rows in (("cast centres", cond), ("random target", marg)):
            sel = [r for r in rows if r["kind"] == kind]
            if sel:
                add(f"tg {kind}: hits ({label})", sum(r["simulated"] for r in sel), sum(r["observed"] for r in sel))
        sel = [r for r in cond if r["kind"] == kind]
        if sel:
            add(f"tg {kind}: stays (cast centres)", sum(r["simulated_stays"] for r in sel),
                sum(r["observed_stays"] for r in sel))
    return {"rule": rule.params(), "offline_respond_p": OFFLINE_RESPOND_P, "log_measured": log_obs,
            "log_simulated": log_sim, "checks": checks, "calibration_checks": list(CALIBRATION),
            "passed": all(c["within"] for c in checks.values()),
            "passed_calibration": all(c["within"] for c in checks.values() if c["role"] == "calibration"),
            "passed_held_out": all(c["within"] for c in checks.values() if c["role"] == "held-out"),
            "dropped_pulls": [{"pull": p["id"], "kind": p["kind"], "size": p["size"], "boss_casts": p["boss_casts"],
                               "recorded_dnd_casts": len(p["dnd_casts"])} for p in dropped],
            "pulls_cast_centres": cond, "pulls_random_target": marg,
            "per_pull_within_2x": sum(1 for r in cond if r["ratio"] and 0.5 <= r["ratio"] <= 2) / max(len(cond), 1)}


def calibrate(data_dir: Path, *, runs: int = 96, grid: dict | None = None, log=print) -> dict:
    """Fit the current rule's free constants: a grid over its timing and leak against the log (hits, median and p90
    time inside) and his tg pulls' hits. Nothing is fitted to the offline raids (OFFLINE_RESPOND_P is fixed)."""
    pulls, _ = usable(load_annotated(data_dir))
    lc = log_cast(data_dir)
    centers = all_centers(pulls, known_centers(pulls, lc))
    his = [p for p in pulls if p["kind"] == "his"]
    grid = grid or {"extra_s": [0.0, 0.15, 0.3, 0.45, 0.6, 0.8], "lock": [0.0, 0.3, 0.6], "leak_p": [0.0, 0.15, 0.3]}
    obs_hits = float(sum(lc.hits.values()))
    obs_stay = float(np.median(lc.stays))
    obs_p90 = float(np.quantile(lc.stays, .9))
    table = []
    for extra, lock, leak in itertools.product(grid["extra_s"], grid["lock"], grid["leak_p"]):
        rule = R.CurrentRule(extra_s=extra, lock_p=(0.0, lock, 0.0, lock), leak_p=leak)
        ls = replay_log(rule, lc, runs=runs)
        hc = replay_pulls(rule, his, conditional=True, runs=max(runs // 2, 16), centers=centers)
        his_ratio = sum(r["simulated"] for r in hc) / max(sum(r["observed"] for r in hc), 1)
        terms = [math.log(max(ls["hits"], 1e-3) / obs_hits), math.log(max(ls["stay_median"] or 1e-3, 1e-3) / obs_stay),
                 math.log(max(ls["stay_p90"] or 1e-3, 1e-3) / obs_p90), math.log(max(his_ratio, 1e-3))]
        loss = float(sum(x * x for x in terms))
        table.append({"extra_s": extra, "lock": lock, "leak_p": leak, "log_hits": round(ls["hits"], 2),
                      "log_stay_median": ls["stay_median"], "log_stay_p90": ls["stay_p90"],
                      "his_tg_ratio": round(his_ratio, 3), "loss": round(loss, 4)})
        log(f"calibrate extra={extra} lock={lock} leak={leak} loss={loss:.3f} hits={ls['hits']:.1f} "
            f"stay={ls['stay_median']} his={his_ratio:.2f}")
    best = min(table, key=lambda r: r["loss"])
    rule = R.CurrentRule(extra_s=best["extra_s"], lock_p=(0.0, best["lock"], 0.0, best["lock"]),
                         leak_p=best["leak_p"])
    return {"best": best, "rule": rule.params(), "offline_respond_p": OFFLINE_RESPOND_P, "table": table,
            "near_best": sum(1 for r in table if r["loss"] < 0.05)}
