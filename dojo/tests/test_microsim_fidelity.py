"""The fidelity gate's machinery on a synthetic pull and log (no local data)."""

import json

import pytest

np = pytest.importorskip("numpy")

from leeroy_dojo.microsim import arena as A  # noqa: E402
from leeroy_dojo.microsim import fidelity as F  # noqa: E402
from leeroy_dojo.microsim import rules as R  # noqa: E402

START = 1_000_000


def synthetic(tmp_path, hits_inside=2, offline_hits=11):
    rng = np.random.default_rng(0)
    pts = {str(10 + i): (float(x), float(y)) for i, (x, y) in enumerate(rng.normal(0, 5, (10, 2)))}
    roles = ["tank", "healer", "melee", "ranged"]

    def pull(pid, kind, start, casts, hits, boss_casts=12):
        tracks = {g: [[s, x, y, 100] for s in range(0, 60)] for g, (x, y) in pts.items()}
        members = {g: {"role": roles[i % 4], "class": 1, "deaths": 0, "dnd_hits": hits.get(g, 0),
                       "dnd_stays": 1 if hits.get(g) else 0} for i, g in enumerate(pts)}
        return {"id": pid, "kind": kind, "difficulty": 1, "size": 10, "outcome": "killed", "start_ms": start,
                "end_ms": start + 60_000, "upd_mean_ms": 40, "members": members, "boss": [], "dnd_casts": casts,
                "boss_casts": boss_casts, "tracks": tracks}

    c = np.array(pts["10"])
    inside = [g for g, p in pts.items() if np.hypot(*(np.array(p) - c)) < A.R_EFF]
    his = pull("p-his", "his", START, [9], {g: hits_inside for g in inside})
    off = pull("p-off", "offline", START + 100_000, [10, 40], {g: offline_hits for g in inside})
    full = pull("p-full", "offline", START + 200_000, [10], {g: 40 for g in inside}, boss_casts=64)
    (tmp_path / "pulls.json").write_text(json.dumps([his, off, full]), encoding="utf-8")
    cast_ms = START + 9_500
    ev = []
    for g in inside:
        ev += [[cast_ms + 60, "AURA_APPLIED", int(g)], [cast_ms + 1400, "AURA_REMOVED", int(g)]]
        ev += [[cast_ms + 250, "PERIODIC_DAMAGE", int(g)], [cast_ms + 1250, "PERIODIC_DAMAGE", int(g)]]
    ev += [[cast_ms + 250 + 1000 * k, "PERIODIC_DAMAGE", 0] for k in range(1, 11)]
    log = {"casts": [{"ms": cast_ms, "spell": 72108, "events": sorted(ev)}]}
    (tmp_path / "log_dnd.json").write_text(json.dumps(log), encoding="utf-8")
    return pts, inside


def test_find_center_puts_exactly_the_logged_members_inside():
    rng = np.random.default_rng(4)
    pos = rng.normal(0, 7, (12, 2))
    lay = A.Layout(pos, np.zeros(12, dtype=np.int64), np.ones(12, dtype=bool), guids=[str(i) for i in range(12)])
    c = np.array([1.0, -2.0])
    inside = [str(i) for i in range(12) if np.hypot(*(pos[i] - c)) < A.R_EFF]
    found = F.find_center(lay, inside)
    d = np.hypot(*(pos - found).T)
    assert set(np.flatnonzero(d < A.R_EFF).astype(str)) == set(inside)


def test_log_cast_reads_clocks_hits_and_stays(tmp_path):
    pts, inside = synthetic(tmp_path)
    lc = F.log_cast(tmp_path)
    assert lc.layout.at_s == pytest.approx(9.5)
    assert sorted(lc.inside_at_landing) == sorted(inside)
    assert lc.ticks[0] == pytest.approx(0.25) and len(lc.ticks) == 11
    assert lc.hits == {g: 2 for g in inside}
    assert lc.stays == [pytest.approx(1.34)] * len(inside)
    assert lc.hit_to_exit == [pytest.approx(1.15)] * len(inside)
    assert lc.updates[0] == 0.0 and any(abs(u - 1.4) < 1e-9 for u in lc.updates)
    assert max(np.diff(lc.updates)) <= 0.71 and lc.updates[-1] > lc.end - 1.0


def test_reconstruct_centers_finds_the_member_it_landed_on(tmp_path):
    synthetic(tmp_path)
    pulls = F.load_annotated(tmp_path)
    his = pulls[0]
    for g in his["members"]:
        his["members"][g]["dnd_hits"] = 0
    c = np.array(his["tracks"]["13"][0][1:3])
    for g, tr in his["tracks"].items():
        if np.hypot(tr[0][1] - c[0], tr[0][2] - c[1]) < A.R_EFF:
            his["members"][g]["dnd_hits"] = 11
    lays = A.layouts_from_pulls([his])
    found = F.reconstruct_centers(his, lays)[0]
    inside_found = {g for g, tr in his["tracks"].items()
                    if np.hypot(tr[0][1] - found[0], tr[0][2] - found[1]) < A.R_EFF}
    inside_true = {g for g, m in his["members"].items() if m["dnd_hits"]}
    assert inside_found == inside_true


def test_gate_runs_end_to_end_and_reports_every_check(tmp_path):
    synthetic(tmp_path)
    out = F.gate(R.CurrentRule(), tmp_path, runs=16)
    checks = out["checks"]
    assert set(F.CALIBRATION) <= set(checks)
    assert checks["log: bot hits"]["measured"] > 0
    for name, c in checks.items():
        assert c["role"] == ("calibration" if name in F.CALIBRATION else "held-out")
        assert c["ratio"] is None or c["ratio"] > 0
    held = [n for n, c in checks.items() if c["role"] == "held-out"]
    assert "tg offline: hits (cast centres)" in held and "log: first tick to exit, median s" in held
    assert out["passed"] == all(c["within"] for c in checks.values())
    # the pull whose boss cast list is full is left out of every tg check
    assert [p["pull"] for p in out["dropped_pulls"]] == ["p-full"]
    assert {r["pull"] for r in out["pulls_cast_centres"]} == {"p-his", "p-off"}


def test_calibrate_returns_a_best_point_from_its_grid(tmp_path):
    synthetic(tmp_path)
    grid = {"extra_s": [0.0, 0.3], "lock": [0.0], "leak_p": [0.0]}
    out = F.calibrate(tmp_path, runs=8, grid=grid, log=lambda m: None)
    assert out["best"]["extra_s"] in (0.0, 0.3)
    assert out["offline_respond_p"] == 1.0  # fixed, never fitted
    assert len(out["table"]) == 2


def test_a_cast_everyone_leaves_early_keeps_its_full_lifetime(tmp_path):
    pts, inside = synthetic(tmp_path)
    log = json.loads((tmp_path / "log_dnd.json").read_text())
    cast = log["casts"][0]
    cast["events"] = [e for e in cast["events"] if e[2] != 0]  # no creature lines: the last line is the early exit
    (tmp_path / "log_dnd.json").write_text(json.dumps(log))
    lc = F.log_cast(tmp_path)
    assert len(lc.ticks) == A.TICKS and lc.ticks[:2] == [pytest.approx(0.25), pytest.approx(1.25)]
    assert lc.end >= A.DURATION and lc.updates[-1] > A.DURATION - 1.0
    # a body that never leaves takes every tick and stays the whole duration
    out = F.replay_log(R.CurrentRule(respond_p=0.0), lc, runs=4)
    assert out["hits"] == pytest.approx(A.TICKS * len(inside))
    assert out["stay_median"] >= A.DURATION


def test_full_ticks_fills_what_the_log_could_not_show():
    assert F.full_ticks([0.25, 1.25]) == pytest.approx([0.25] + [k + 0.25 for k in range(1, A.TICKS)])
    assert len(F.full_ticks([1.1, 3.1])) == A.TICKS  # the landing tick missed everyone
    with pytest.raises(ValueError):
        F.full_ticks([])


def test_the_owner_never_enters_the_simulated_bot_statistics():
    # one bot and the owner on the landing point; nobody moves, so each stays the whole duration
    lay = A.Layout(np.array([[0.0, 0.0], [0.5, 0.0], [30.0, 0.0]]), np.array([3, 3, 1]), np.ones(3, dtype=bool),
                   guids=["10", A.OWNER_GUID, "11"], bot=np.array([True, False, True]))
    lc = F.LogCast(lay, np.zeros(2), [0.0, 0.6, 1.2], [0.25] + [float(k) for k in range(1, A.TICKS)], 10.03,
                   {}, [], [], [], [])
    out = F.replay_log(R.CurrentRule(respond_p=0.0), lc, runs=4)
    assert out["stays_per_run"] == 1.0  # the bot's stay only, not the owner's
    assert out["hits"] == A.TICKS and out["hit_members"] == 1.0
    assert out["by_role_stay_median"] == {"ranged": pytest.approx(10.03)}
