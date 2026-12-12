"""His steps, the style model and the discriminator, plus the X2 optimiser; synthetic data only."""

import math
import sqlite3

import pytest

np = pytest.importorskip("numpy")

from leeroy_dojo.microsim import arena as A  # noqa: E402
from leeroy_dojo.microsim import policy_env as P  # noqa: E402
from leeroy_dojo.microsim import style as S  # noqa: E402
from leeroy_dojo.microsim import sweep as W  # noqa: E402

STEP = A.RUN_SPEED * P.STEP_S


def test_classify_reads_stands_straights_and_turns():
    pts = [[0, 0], [0, 0], [STEP, 0], [2 * STEP, 0], [2 * STEP, STEP], [2 * STEP, STEP], [STEP, STEP]]
    seq = S.classify(np.asarray(pts, float), heading0=0.0)
    # stand, straight, straight, +90 (class 3), stand, 180 from the last heading (+90 again: class 3)
    assert seq.tolist() == [0, 1, 1, 3, 0, 3]


def test_contexts_follow_the_environment():
    seq = np.array([0, 0, 1, 1, 1, 3, 0])
    ctx = S.contexts(seq)
    # prev class * 5 + bucket(run length): runs 1,2 standing; then moving 1,2,3,4; then standing 1
    assert ctx.tolist() == [0, 1, 0 * 5 + 1 + 0, 5 + 0, 5 + 1, 5 + 1, 10 + 2]
    env_ctx = P.context(np.array([1]), np.array([4]))
    assert env_ctx.tolist() == [7]


def test_fit_bc_gives_a_distribution_per_context():
    rng = np.random.default_rng(0)
    seqs = [rng.choice(9, 200, p=[0.7, 0.2] + [0.1 / 7] * 7) for _ in range(5)]
    bc = S.fit_bc(seqs)
    assert bc.shape == (P.N_CTX, P.N_ACT)
    np.testing.assert_allclose(np.exp(bc).sum(1), 1.0)
    assert np.exp(bc[0, 0]) > 0.5


def test_auc_score_and_discriminator():
    assert S.auc_score(np.array([2.0, 3.0]), np.array([0.0, 1.0])) == 1.0
    assert S.auc_score(np.array([1.0]), np.array([1.0])) == 0.5
    rng = np.random.default_rng(1)
    a = rng.normal(0, 1, (400, 12))
    b = rng.normal(0, 1, (400, 12))
    assert abs(S.discriminator_auc(a, b) - 0.5) < 0.08
    c = rng.normal(1.5, 1, (400, 12))
    assert S.discriminator_auc(a, c) < 0.2 or S.discriminator_auc(c, a) > 0.8


def test_window_features_shape_and_values():
    seq = np.array([0] * 8 + [1] * 4 + [2, 0, 0, 0])
    f = S.window_features(seq)
    assert f.shape == (1, 12)
    assert f[0, 0] == pytest.approx(11 / 16) and f[0, 6] == pytest.approx(1 / 16) and f[0, 11] == 1.0


def test_his_runs_put_moves_on_the_bot_clock(tmp_path):
    db = sqlite3.connect(tmp_path / "move.db")
    db.execute("CREATE TABLE sample (t INTEGER, map INTEGER, x INTEGER, y INTEGER, o INTEGER, f INTEGER)")
    rows, t, x = [], 0, 0
    for _ in range(40):  # 4 s standing, sampled at 10 Hz
        rows.append((t, 631, 0, 0, 0, S.COMBAT))
        t += 100
    for _ in range(10):  # 1 s running at 28 yd/s: 28 yd, which takes a bot 4 s
        x += 280
        rows.append((t, 631, x, 0, 0, S.COMBAT))
        t += 100
    for _ in range(40):
        rows.append((t, 631, x, 0, 0, S.COMBAT))
        t += 100
    db.executemany("INSERT INTO sample VALUES (?,?,?,?,?,?)", rows)
    db.commit()
    db.close()
    runs = S.his_runs(tmp_path / "move.db")
    assert len(runs) == 1
    seq = S.classify(*runs[0])
    moving = int(np.sum(seq > 0))
    assert moving == pytest.approx(16, abs=1)  # 4 s of the bot clock in 0.25 s steps
    assert set(seq[seq > 0].tolist()) == {1}


def test_cma_es_finds_a_quadratic_minimum():
    target = np.array([0.2, 0.7, 0.5])
    (fbest, xbest), hist = W.cma_es(lambda x: float(np.sum((x - target) ** 2)), np.full(3, 0.5), 0.3, 30, 10, 0,
                                    log=lambda m: None)
    assert fbest < 1e-3
    np.testing.assert_allclose(xbest, target, atol=0.05)


def test_sweep_space_round_trips_a_rule():
    from leeroy_dojo.microsim import rules as R
    rule = R.CurrentRule(extra_s=0.3, extra_spread_s=0.2, lock_p=(0, 0.4, 0, 0.4), margin=2.0, leak_p=0.1,
                         disperse_yd=5.0)
    back = W.decode(W.encode(rule), rule)
    for k, v in rule.params().items():
        if isinstance(v, tuple):
            np.testing.assert_allclose(back.params()[k], v)
        else:
            assert back.params()[k] == pytest.approx(v)


def test_objective_counts_hits_and_dps():
    from leeroy_dojo.microsim.rules import Metrics
    m = Metrics(1, 1, 1.0, 0.5, 1.0, 0.0, None, None, None, None, 3.0, 1.0)
    assert W.objective(m) == pytest.approx(0.5 + P.W_DPS * 3.0)
    assert math.isfinite(W.objective(m))
