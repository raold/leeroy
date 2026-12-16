"""The Death and Decay arena: spell facts, exact clocks, landing under the target, and the current rule."""

import pytest

np = pytest.importorskip("numpy")

from leeroy_dojo.microsim import arena as A  # noqa: E402
from leeroy_dojo.microsim import rules as R  # noqa: E402

UPDATES = [0.0, 0.6, 1.2, 1.8, 2.4, 3.0, 3.6, 4.2, 4.8, 5.4, 6.0, 6.6, 7.2, 7.8, 8.4, 9.0, 9.6]
TICKS = [0.25] + [float(k) for k in range(1, 11)]
END = 10.03  # the last tick lands just before the effect is removed, as in a real log


def layout(points, roles=None):
    pts = np.asarray(points, dtype=float)
    n = len(pts)
    return A.Layout(pts, np.asarray(roles if roles is not None else [3] * n), np.ones(n, dtype=bool))


def run(points, vel_fn, dt=0.05, center=(0.0, 0.0), until=10.6):
    lay = layout(points)
    clocks = A.fixed_clocks(UPDATES, TICKS, END, 1)
    st = A.new_state([lay], np.asarray([center]), clocks)
    while st.t < until - 1e-9:
        A.advance(st, vel_fn(st), dt)
    A.close_stays(st)
    return st


def test_spell_facts():
    assert A.R_EFF == 9.5  # 8 yd radius plus the target's combat reach
    assert A.TICKS == 11   # SPELL_ATTR5_EXTRA_INITIAL_PERIOD: a tick on landing, then ten more
    assert A.SPELLS == {"10": 71001, "25": 72108, "10h": 72109, "25h": 72110}
    assert A.DURATION == 10.0 and A.TARGET_MAP_INTERVAL == 0.5


def test_standing_inside_takes_every_tick_and_the_edge_is_the_reach():
    st = run([[0, 0], [9.4, 0], [9.6, 0]], lambda s: np.zeros_like(s.pos))
    assert st.hits[0].tolist() == [11, 11, 0]
    assert st.stays and max(st.stays) == pytest.approx(END)


def test_walking_out_counts_ticks_until_the_next_target_map_update():
    # straight out at 7 yd/s from the centre: crosses 9.5 yd at 1.357 s, removed at the 1.8 s update
    st = run([[0, 0]], lambda s: np.tile([[[A.RUN_SPEED, 0.0]]], (1, 1, 1)) * (s.t < 3))
    assert st.hits[0, 0] == 2  # 0.25 and 1.0; the 2.0 tick comes after the 1.8 s removal
    assert st.stays == [pytest.approx(1.8)]
    assert st.hit_to_exit == [pytest.approx(1.55)]


def test_step_length_does_not_change_the_outcome():
    def vel(s):
        return np.where((s.t < 2.0), 1.0, 0.0) * np.tile([[[A.RUN_SPEED, 0.0]]], (1, 3, 1))
    a = run([[0, 0], [-3, 1], [5, -2]], vel, dt=0.05)
    b = run([[0, 0], [-3, 1], [5, -2]], vel, dt=0.25)
    assert a.hits.tolist() == b.hits.tolist()
    np.testing.assert_allclose(a.inside_s, b.inside_s, atol=1e-9)
    np.testing.assert_allclose(a.pos, b.pos, atol=1e-9)


def test_a_step_longer_than_the_limit_is_refused():
    lay = layout([[0, 0]])
    st = A.new_state([lay], np.zeros((1, 2)), A.fixed_clocks(UPDATES, TICKS, END, 1))
    with pytest.raises(ValueError):
        A.advance(st, np.zeros((1, 1, 2)), 0.3)


def test_it_lands_where_the_target_stands_at_the_landing():
    lay = layout([[0, 0], [30, 0]])
    clocks = A.fixed_clocks(UPDATES, TICKS, END, 1).shifted(np.array([1.0]))
    st = A.new_state([lay], None, clocks, t0=0.0, targets=np.array([0]))
    vel = np.array([[[A.RUN_SPEED, 0.0], [0.0, 0.0]]])
    for _ in range(8):  # 2 s: the target walks 7 yd before the landing at 1 s, then 7 more
        A.advance(st, vel, 0.25)
    np.testing.assert_allclose(st.center[0], [7.0, 0.0], atol=1e-9)


def test_sampled_clocks_respect_the_core():
    c = A.sample_clocks(np.random.default_rng(0), 500)
    gaps = np.diff(np.where(np.isfinite(c.updates), c.updates, np.nan), axis=1)
    assert np.nanmin(gaps) >= A.TARGET_MAP_INTERVAL - 1e-9 or np.nanmin(gaps) > A.MAX_STEP_S
    assert np.all(c.updates[:, 0] == 0.0)
    assert np.all(np.isfinite(c.ticks).sum(1) == A.TICKS)
    assert np.all(c.ticks[:, 0] < 0.35) and np.all(np.diff(c.ticks, axis=1) > A.MAX_STEP_S)
    assert np.all(c.end >= A.DURATION)


def test_current_rule_walks_out_to_its_exit_point_and_stays_out():
    lay = layout([[0, 0], [3, 0], [0, -6], [20, 0]], roles=[0, 1, 2, 3])
    rule = R.CurrentRule(lock_p=(0, 0, 0, 0), leak_p=0.0)
    clocks = A.fixed_clocks(UPDATES, TICKS, END, 1)
    st = R.run_batch(rule, [lay], np.zeros((1, 2)), clocks, np.random.default_rng(1), snapshot_every=0.25)
    at9 = st.track[36, 0]  # 9 s after the landing: still waiting outside
    d = np.hypot(at9[:, 0], at9[:, 1])
    np.testing.assert_allclose(d[:3], A.R_EFF + rule.margin, atol=1e-6)
    still = R.run_batch(R.stand_still, [lay], np.zeros((1, 2)), clocks, np.random.default_rng(1))
    assert st.hits.sum() < still.hits.sum() == 33
    assert st.hits[0, 3] == 0


def test_current_rule_goes_home_after_the_effect_and_leaks_back_when_asked():
    lay = layout([[0, 0], [2, 0]])
    clocks = A.fixed_clocks(UPDATES, TICKS, END, 1)
    st = R.run_batch(R.CurrentRule(lock_p=(0, 0, 0, 0)), [lay], np.zeros((1, 2)), clocks, np.random.default_rng(2))
    d = np.hypot(st.pos[0, :, 0], st.pos[0, :, 1])
    assert np.all(d < A.R_EFF + 1.6 - 3.0)  # once it ends they walk back to their spots
    leaky = R.run_batch(R.CurrentRule(lock_p=(0, 0, 0, 0), leak_p=1.0), [lay], np.zeros((1, 2)), clocks,
                        np.random.default_rng(2))
    assert len(leaky.stays) > len(st.stays)  # walked back in and was moved out again


def test_disperse_spreads_casters_and_leaves_melee():
    lay = layout([[0, 0], [0.5, 0], [1.0, 0], [0, 0.5]], roles=[3, 3, 1, 2])
    rule = R.CurrentRule(disperse_yd=6.0)
    clocks = A.fixed_clocks(UPDATES, TICKS, END, 1).shifted(np.array([4.0]))
    st = R.run_batch(rule, [lay], np.full((1, 2), 100.0), clocks, np.random.default_rng(3), pre_s=0.0)
    p = st.pos[0]
    casters = p[:3]
    dmin = min(np.hypot(*(casters[i] - casters[j])) for i in range(3) for j in range(i + 1, 3))
    assert dmin > 3.0
    np.testing.assert_allclose(p[3], [0, 0.5])


def test_evaluate_is_reproducible_and_scores_standing_worse():
    lays = [layout(np.random.default_rng(k).normal(0, 4, (10, 2)), roles=[k % 4 for k in range(10)])
            for k in range(3)]
    rule = R.CurrentRule()
    a = R.evaluate(rule, lays, runs=8, seed=5)
    b = R.evaluate(rule, lays, runs=8, seed=5)
    assert a.as_dict() == b.as_dict()
    still = R.evaluate(R.stand_still, lays, runs=8, seed=5)
    assert still.hits_per_cast > a.hits_per_cast
    assert still.dps_loss_s_per_member_cast == 0.0


def test_load_current_falls_back_to_defaults(tmp_path):
    rule, offline = R.load_current(tmp_path)
    assert rule == R.CurrentRule() and offline == 1.0
