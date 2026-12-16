"""The comparison table and the keep/kill verdict, on synthetic data."""

import json

import pytest

np = pytest.importorskip("numpy")

from leeroy_dojo.microsim import compare as C  # noqa: E402
from leeroy_dojo.microsim import policy_env as P  # noqa: E402

from test_microsim_fidelity import synthetic  # noqa: E402


def row(name, hits, auc):
    return {"name": name, "hits_per_member_cast": hits, "auc": auc}


def test_verdict_keeps_only_when_every_condition_holds(tmp_path):
    (tmp_path / "fidelity.json").write_text(json.dumps({"passed": True}))
    keep = [row("current rule", 1.0, 0.8), row("sweep winner (X2)", 0.6, 0.8), row("policy a", 0.55, 0.65)]
    assert C.keep_or_kill(tmp_path, keep)["verdict"] == "KEEP"
    no_auc = [row("current rule", 1.0, 0.8), row("sweep winner (X2)", 0.6, 0.8), row("policy a", 0.55, 0.95)]
    assert C.keep_or_kill(tmp_path, no_auc)["verdict"] == "KILL"
    loses = [row("current rule", 1.0, 0.8), row("sweep winner (X2)", 0.5, 0.8), row("policy a", 0.55, 0.6)]
    assert C.keep_or_kill(tmp_path, loses)["verdict"] == "KILL"
    (tmp_path / "fidelity.json").write_text(json.dumps({"passed": False}))
    assert C.keep_or_kill(tmp_path, keep)["verdict"] == "KILL"


def test_keep_needs_one_policy_to_meet_every_condition(tmp_path):
    (tmp_path / "fidelity.json").write_text(json.dumps({"passed": True}))
    # one policy has the hits, another the AUC: neither meets both, so no KEEP
    split = [row("current rule", 1.0, 0.8), row("sweep winner (X2)", 0.6, 0.8), row("policy hits", 0.5, 0.98),
             row("policy style", 0.9, 0.6)]
    out = C.keep_or_kill(tmp_path, split)
    assert out["verdict"] != "KEEP" and out["policies_meeting_every_keep_condition"] == []
    both = split + [row("policy both", 0.55, 0.65)]
    out = C.keep_or_kill(tmp_path, both)
    assert out["verdict"] == "KEEP" and out["policies_meeting_every_keep_condition"] == ["policy both"]


def test_compare_runs_every_row_on_synthetic_data(tmp_path):
    synthetic(tmp_path)
    rng = np.random.default_rng(0)
    np.save(tmp_path / "his_windows.npy", rng.random((200, 12)))
    np.save(tmp_path / "bc.npy", np.log(np.full((P.N_CTX, P.N_ACT), 1 / P.N_ACT)))
    weights = {"pi.0.weight": rng.normal(0, 0.1, (8, P.OBS_DIM)), "pi.0.bias": np.zeros(8),
               "pi.2.weight": rng.normal(0, 0.1, (P.N_ACT, 8)), "pi.2.bias": np.zeros(P.N_ACT)}
    np.savez(tmp_path / "policy.npz", **weights)
    out = C.compare(tmp_path, runs=4, policies=[tmp_path / "policy.npz"], log=lambda m: None)
    names = [r["name"] for r in out["table"]]
    assert names[0] == "current rule" and "stand still" in names and names[-1].startswith("policy")
    still = next(r for r in out["table"] if r["name"] == "stand still")
    assert still["moving_s_per_member_cast"] == 0 and still["stand_share"] == 1.0
    assert out["verdict"]["policies"] == 1
