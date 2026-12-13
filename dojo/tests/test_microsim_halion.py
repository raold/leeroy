"""The Halion arena (Fiery Combustion), its current rule and its gate, on synthetic data only."""

import json

import pytest

np = pytest.importorskip("numpy")

from leeroy_dojo.microsim import arena as A  # noqa: E402
from leeroy_dojo.microsim import halion_arena as H  # noqa: E402
from leeroy_dojo.microsim import halion_gate as G  # noqa: E402
from leeroy_dojo.microsim import halion_rules as HR  # noqa: E402


def test_facts_fire_radius_and_blast():
    assert H.fire_radius(1) == pytest.approx(6.6)
    assert H.fire_radius(16) == pytest.approx(15.6)
    assert H.explosion_damage(16, "25h") == pytest.approx((1500 + 1250 * 16) * 1.25 * 1.5)
    assert H.explosion_damage(1, "10") == pytest.approx(2750)
    # stock avoid aoe sees the unscaled 6 yd plus both reaches: wider than the fire at 1 stack, narrower at 16
    rule = HR.CurrentRule()
    assert rule.perceived(np.array(1.1)) == pytest.approx(9.7) and 9.7 > H.fire_radius(1)
    assert rule.perceived(np.array(2.6)) == pytest.approx(12.7) and 12.7 < H.fire_radius(16)


def _bodies(points, roles):
    pos = np.asarray(points, dtype=float)[None]
    role = np.asarray(roles)[None]
    alive = np.ones(role.shape, dtype=bool)
    return pos, role, alive, alive.copy()


def _run(state, rule=None, dt=0.1):
    view = HR.make_view(state, dt)
    if rule is not None and hasattr(rule, "reset"):
        rule.reset(view, np.random.default_rng(0), state.ep)
    while state.t < H.stop_time(state) - 1e-9:
        view = HR.make_view(state, dt)
        vel, drop = (rule or HR.stand_still)(view)
        H.advance(state, vel, drop, dt)
    return state


def _episode(role, alive, bot, target, tank=0, casts=1, parity=0, seed=0):
    ep = H.draw_episode(np.random.default_rng(seed), role, alive, bot, casts=casts, meteors=False,
                        tank=np.full(len(role), tank))
    ep.target[:, 0] = target
    ep.parity0 = np.full(len(role), parity)
    ep.breath_at[:] = np.inf
    return ep


def test_a_debuff_left_alone_expires_on_16_stacks_and_burns_wide():
    # carrier at the centre, an ally inside the blast, one outside it but inside the 15.6 yd fire, the tank far
    pos, role, alive, bot = _bodies([[-40, 0], [0, 0], [10, 0], [14, 0]], [0, 3, 3, 3])
    st = H.new_state(pos, role, alive, bot, _episode(role, alive, bot, target=1), "25", t0=0.0)
    st.lethal = False
    _run(st)
    assert st.drop_how[0, 0] == 2 and st.stacks[0, 0] == 16
    assert st.drop_at[0, 0] == pytest.approx(30.0, abs=0.35)
    assert st.patch_r[0, 0] == pytest.approx(15.6)
    assert st.expl_hits[0, 0] == 1  # the near ally only, never the carrier
    assert st.fire_hits_other[0, 0] in (118, 120)  # two allies, 59-60 ticks each
    assert st.fire_hits_self[0, 0] in (59, 60)
    own_fire = st.fire_hits_self[0, 0] * H.mean(H.FIRE_DAMAGE["25"])
    assert st.carrier_damage[0, 0] == pytest.approx(15 * H.DOT_DAMAGE + own_fire)


def test_the_current_rule_runs_with_nitro_and_drops_at_its_spot():
    pos, role, alive, bot = _bodies([[-15, 0], [0, 0], [-10, 5], [-12, -5]], [0, 3, 1, 2])
    st = H.new_state(pos, role, alive, bot, _episode(role, alive, bot, target=1, parity=0), "25h", t0=0.0)
    _run(st, HR.CurrentRule())
    d = np.hypot(*H.SPOT_A)
    assert st.drop_how[0, 0] == 1
    assert (d - 4.0) / (A.RUN_SPEED * H.NITRO) + 0.1 <= st.drop_at[0, 0] <= (d - 4.0) / (A.RUN_SPEED * H.NITRO) + 0.45
    assert st.stacks[0, 0] == 2  # one 2 s tick on the way
    assert np.hypot(*(st.patch_c[0, 0] - np.asarray(H.SPOT_A))) <= 4.0 + 1e-6
    assert st.expl_hits[0, 0] == 0


def test_the_spot_follows_the_meteor_ping_pong():
    pos, role, alive, bot = _bodies([[-15, 0], [0, 0]], [0, 3])
    st = H.new_state(pos, role, alive, bot, _episode(role, alive, bot, target=1, parity=1), "25", t0=0.0)
    _run(st, HR.CurrentRule())
    assert np.hypot(*(st.patch_c[0, 0] - np.asarray(H.SPOT_B))) <= 4.0 + 1e-6


def test_a_fire_bigger_than_stock_sees_keeps_burning_its_neighbours():
    # an old 16-stack fire at the origin: stock perceives 12.7 yd, it burns 15.6 yd
    pos, role, alive, bot = _bodies([[-45, 0], [13.5, 0], [3, 0], [30, 30]], [0, 3, 3, 3])
    ep = _episode(role, alive, bot, target=3, casts=2)
    ep.cast_at[:, 0] = 200.0  # the debuff itself never comes within the run
    st = H.new_state(pos, role, alive, bot, ep, "25", t0=0.0)
    st.lethal = False
    mask = np.array([[False, True]])
    H.seed_fires(st, mask, np.zeros((1, 2, 2)), np.full((1, 2), 16), np.full((1, 2), -0.5))
    rule = HR.CurrentRule()
    view = HR.make_view(st, 0.1)
    rule.reset(view, np.random.default_rng(0), ep)
    for _ in range(100):
        view = HR.make_view(st, 0.1)
        vel, drop = rule(view)
        H.advance(st, vel, drop, 0.1)
    assert np.hypot(*st.pos[0, 1]) == pytest.approx(13.5)  # outside what it perceives: it stays, inside the fire
    assert np.hypot(*st.pos[0, 2]) == pytest.approx(17.0)  # 7 yd, still inside what it perceives, 7 more
    assert st.fire_hits_other[0, 1] >= 10  # the one that stayed took a tick a second


def test_twilight_bodies_are_out_of_the_blast_and_only_heroic_fire_reaches_them():
    for diff, expect in (("25", 0), ("25h", 1)):
        pos, role, alive, bot = _bodies([[-40, 0], [0, 0], [5, 0]], [0, 3, 3])
        st = H.new_state(pos, role, alive, bot, _episode(role, alive, bot, target=1), diff, t0=0.0)
        st.twilight[0, 2] = True
        st.lethal = False
        _run(st)
        assert st.expl_hits[0, 0] == 0
        assert (st.fire_hits_other[0, 0] > 0) == bool(expect)


def test_evaluate_is_deterministic_and_the_rule_beats_standing_still():
    lays = [HR.formation_layout(25, 0, 1)]
    a = HR.evaluate(HR.CurrentRule(), lays, runs=4, seed=3)
    b = HR.evaluate(HR.CurrentRule(), lays, runs=4, seed=3)
    still = HR.evaluate(HR.stand_still, lays, runs=4, seed=3)
    assert a == b
    assert a.hits_other_per_cast < still.hits_other_per_cast
    assert a.stacks_at_drop < 3 < still.stacks_at_drop
    assert a.drops["rule"] == 1.0


def test_formation_layout_is_the_rs_line():
    lay = HR.formation_layout(25, 0, 0)
    assert len(lay.role) == 25 and list(np.bincount(lay.role, minlength=4)) == [3, 6, 8, 8]
    d = np.hypot(lay.pos[:, 0], lay.pos[:, 1])
    assert np.all(d[lay.role == 2] <= 18.0 + 4.5) and np.all(d[lay.role == 3] >= 20.0 - 0.1)


# --- the gate on synthetic pulls --------------------------------------------------------------------------------

def synthetic_pull(pid="p1", boss_casts=30, owner_apps=0, apps=4, casts=(16, 41, 66, 91), seconds=200):
    lay = HR.formation_layout(25, 0, 7)
    members, tracks = {}, {}
    for i, (p, r) in enumerate(zip(lay.pos, lay.role)):
        g = str(i + 2)
        members[g] = {"role": A.ROLES[r], "class": 1, "deaths": 0, "comb_apps": 0, "comb_ticks": 0, "mark_casts": 0,
                      "expl_hits": 0, "fire_hits": 0, "fire_damage": 0, "fire_debuffs": 0, "fire_max_stack": 0}
        x, y = p[0] + H.HOME[0], p[1] + H.HOME[1]
        tracks[g] = [[s, x, y, 100] for s in range(seconds)]
    for g in ("10", "11", "12", "13")[:apps]:
        members[g]["comb_apps"] = 1
    if owner_apps:  # the owner takes the first ranged slot's place
        members["1"] = dict(members.pop("20"), comb_apps=owner_apps, comb_ticks=15 * owner_apps)
        tracks["1"] = tracks.pop("20")
    return {"id": pid, "kind": "his", "difficulty": 1, "size": 25, "outcome": "killed", "start_ms": 1_000_000,
            "end_ms": 1_000_000 + seconds * 1000, "upd_mean_ms": 30, "members": members, "boss": [],
            "boss_target": [], "casts": [[74562, s] for s in casts], "boss_casts": boss_casts,
            "comb_casts": list(casts), "meteor_casts": [], "breath_casts": [], "tracks": tracks, "deaths": []}


def test_the_scout_names_why_a_pull_cannot_carry_the_gate():
    capped = G.scout_pull(synthetic_pull(boss_casts=64, apps=4, casts=(16,)))
    assert "cast_list_capped" in capped["unusable"] and "raid_down_through_casts" in capped["unusable"]
    owner = G.scout_pull(synthetic_pull(owner_apps=3))
    assert "owner_carried" in owner["unusable"]
    short = synthetic_pull(seconds=5, apps=0, casts=())
    assert {"test_pull", "no_combustion"} <= set(G.scout_pull(short)["unusable"])
    assert G.scout_pull(synthetic_pull())["unusable"] == []


def test_without_a_usable_pull_or_log_the_gate_is_blocked(tmp_path):
    pulls = [synthetic_pull(boss_casts=64, owner_apps=3)]
    (tmp_path / "halion_pulls.json").write_text(json.dumps(pulls), encoding="utf-8")
    out = G.gate(tmp_path, runs=4)
    assert out["status"] == "BLOCKED (data)" and out["passed"] is False
    assert [m["source"].split(" ")[0] for m in out["missing"]] == ["his", "a", "a"]
    assert out["informative"]["measured_bot_carries"] == 4


def synthetic_log(pull, carries):
    """Parsed events of bot carries: applied, a tick and a dose, removed 2.5 s later, the fire's ticks after."""
    ev = []
    t0 = pull["start_ms"]
    for k, (g, s) in enumerate(carries):
        g = int(g)
        ms = t0 + int(s * 1000)
        ev += [[ms, "AURA_APPLIED", 74562, 0, g, 0], [ms, "AURA_APPLIED", 74567, g, g, 0],
               [ms + 2000, "PERIODIC_DAMAGE", 74562, 0, g, 0], [ms + 2000, "AURA_APPLIED_DOSE", 74567, g, g, 2],
               [ms + 2500, "AURA_REMOVED", 74562, 0, g, 0]]
        ev += [[ms + 2500 + 1100 + 1000 * j, "DAMAGE", 75882, -(100 + k), 0, 0] for j in range(5)]
    return {"events": sorted(ev)}


def test_carries_are_read_from_the_log():
    pull = synthetic_pull()
    log = synthetic_log(pull, [("10", 16.0), ("11", 41.0)])
    log["events"].append([pull["start_ms"] + 43_600, "DAMAGE", 75882, -101, 12, 0])  # fire on another member
    log["events"].append([pull["start_ms"] + 43_500, "DAMAGE", 74607, 11, 13, 0])    # the blast on another
    carries = G.carries_from_log(pull, G._pull_events(pull, log))
    assert [(c["carrier"], c["applied_s"], c["removed_s"], c["stacks"], c["how"]) for c in carries] == [
        ("10", 16.0, 18.5, 2, "removed"), ("11", 41.0, 43.5, 2, "removed")]
    assert carries[1]["blast_victims"] == ["13"] and carries[1]["fire_other"] == 1
    assert all(c["fire_linked"] for c in carries)


def test_with_a_log_the_gate_replays_every_bot_carry(tmp_path):
    pull = synthetic_pull()
    (tmp_path / "halion_pulls.json").write_text(json.dumps([pull]), encoding="utf-8")
    log = synthetic_log(pull, [("10", 16.0), ("11", 41.0), ("12", 66.0)])
    (tmp_path / "log_halion.json").write_text(json.dumps(log), encoding="utf-8")
    out = G.gate(tmp_path, runs=4, log=lambda *_: None)
    assert out["status"] in ("PASSED", "FAILED (kill: fidelity)")
    res = out["log_gate"][0]
    assert res["carries"] == 3 and len(res["per_carry_simulated"]) == 3
    roles = {name: c["role"] for name, c in res["checks"].items()}
    assert [n for n, r in roles.items() if r == "calibration"] == list(G.LOG_CALIBRATION)
    assert res["checks"]["log: stacks at the drop, mean"]["measured"] == 2.0
    assert res["informative"]["log vs tg totals"]["log"]["applications"] == 3
