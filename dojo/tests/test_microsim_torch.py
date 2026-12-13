"""The batched Torch environment against the numpy reference, and the trainer's stop, resume and export."""

import json

import pytest

np = pytest.importorskip("numpy")
torch = pytest.importorskip("torch")

from leeroy_dojo.microsim import arena as A  # noqa: E402
from leeroy_dojo.microsim import policy_env as P  # noqa: E402
from leeroy_dojo.microsim import ppo  # noqa: E402
from leeroy_dojo.microsim.torch_env import TorchEnv  # noqa: E402


def layouts(k=4, n=12):
    rng = np.random.default_rng(9)
    out = []
    for i in range(k):
        pos = rng.normal(0, 5, (n, 2))
        alive = np.ones(n, dtype=bool)
        alive[-1] = i % 2 == 0
        out.append(A.Layout(pos, np.arange(n) % 4, alive))
    return out


def test_batched_step_matches_the_numpy_reference():
    pool = P.Pool.of(layouts())
    rng = np.random.default_rng(3)
    d = P.draw(rng, pool, 32)
    ref = P.PolicyEnv()
    env = TorchEnv(pool, "cpu", torch.float64)
    o1 = ref.reset(d)
    o2 = env.load(d).numpy()
    np.testing.assert_allclose(o1, o2, atol=1e-9)
    for _ in range(P.STEPS):
        a = rng.integers(0, P.N_ACT, (32, A.MAX_AGENTS)) * (rng.random((32, A.MAX_AGENTS)) < 0.4)
        o1, r1, h1, done1 = ref.step(a)
        o2, r2, h2, done2 = env.step(torch.as_tensor(a))
        np.testing.assert_allclose(o1, o2.numpy(), atol=1e-9)
        np.testing.assert_allclose(r1, r2.numpy(), atol=1e-9)
        np.testing.assert_array_equal(ref.context(), env.context().numpy())
    assert done1 and done2
    np.testing.assert_array_equal(ref.state.hits, env.s["hits"].numpy())
    assert ref.state.hits.sum() > 0


def test_float32_matches_in_aggregate():
    pool = P.Pool.of(layouts())
    rng = np.random.default_rng(5)
    d = P.draw(rng, pool, 64)
    a64, a32 = TorchEnv(pool, "cpu", torch.float64), TorchEnv(pool, "cpu", torch.float32)
    a64.load(d), a32.load(d)
    for _ in range(P.STEPS):
        a = torch.as_tensor(rng.integers(0, P.N_ACT, (64, A.MAX_AGENTS)) * (rng.random((64, A.MAX_AGENTS)) < 0.4))
        a64.step(a), a32.step(a)
    h64, h32 = a64.s["hits"].sum().item(), a32.s["hits"].sum().item()
    assert abs(h64 - h32) <= 0.01 * h64 + 2


def test_device_reset_draws_like_numpy():
    pool = P.Pool.of(layouts())
    env = TorchEnv(pool, "cpu", torch.float64)
    env.reset(4000, torch.Generator().manual_seed(0))
    s = env.s
    d = P.draw(np.random.default_rng(1), pool, 4000)
    assert s["end"].mean().item() == pytest.approx(d["end"].mean(), abs=0.01)
    assert s["perceive"].mean().item() == pytest.approx(d["perceive"].mean(), abs=0.01)
    assert torch.isfinite(s["updates"]).sum(1).float().mean().item() == pytest.approx(
        np.isfinite(d["updates"]).sum(1).mean(), abs=0.2)
    assert bool(s["alive"][torch.arange(4000), s["target"]].all())


def test_numpy_forward_matches_the_torch_policy():
    agent = ppo.Agent()
    x = torch.randn(50, P.OBS_DIM)
    want = agent.pi(x).detach().numpy()
    got = P.MLPPolicy(ppo.numpy_weights(agent)).logits(x.numpy().astype(np.float64))
    np.testing.assert_allclose(got, want, atol=1e-5)


def test_training_runs_stops_and_resumes(tmp_path):
    bc = np.log(np.full((P.N_CTX, P.N_ACT), 1.0 / P.N_ACT))
    kw = dict(lam=0.1, seed=1, envs=8, device="cpu", threads=1, layouts=layouts(), bc=bc, log=lambda m: None)
    assert ppo.train(tmp_path, iterations=2, **kw) == 0
    run = tmp_path / "runs" / "lam0.1-s1"
    rows = [json.loads(line) for line in (run / "log.jsonl").read_text().splitlines()]
    assert [r["it"] for r in rows] == [1, 2]
    assert (run / "policy.npz").exists() and not (run / "pid").exists()
    summary = json.loads((run / "summary.json").read_text())
    assert summary["iterations"] == 2 and not summary["stopped"]
    (tmp_path / "STOP").write_text("")
    ppo.train(tmp_path, iterations=5, **kw)
    assert json.loads((run / "summary.json").read_text())["stopped"]
    (tmp_path / "STOP").unlink()
    ppo.train(tmp_path, iterations=3, **kw)
    rows = [json.loads(line) for line in (run / "log.jsonl").read_text().splitlines()]
    assert [r["it"] for r in rows] == [1, 2, 3]


def test_the_aura_is_hidden_until_the_member_may_perceive_it():
    pool = P.Pool.of(layouts())
    rng = np.random.default_rng(11)
    d = P.draw(rng, pool, 16)
    d["perceive"] = d["perceive"] + 1.0  # perception a full second after the landing
    ref = P.PolicyEnv()
    env = TorchEnv(pool, "cpu", torch.float64)
    ref.reset(d)
    env.load(d)
    held_hidden = 0
    for _ in range(P.STEPS):
        o1, *_ = ref.step(np.zeros((16, A.MAX_AGENTS), dtype=np.int64))
        o2, *_ = env.step(torch.zeros(16, A.MAX_AGENTS, dtype=torch.long))
        vis = ref.visible()
        np.testing.assert_array_equal(o1[..., P.AURA_FEATURE] > 0, ref.state.aura & vis)
        np.testing.assert_allclose(o1, o2.numpy(), atol=1e-9)
        held_hidden += int((ref.state.aura & ~vis & ref.state.alive).sum())
    assert held_hidden > 0  # the case was exercised: bodies held the aura before they could perceive it
