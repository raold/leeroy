"""A8: one small shared policy trained with PPO in the batched environment, pulled toward his style.

Reward per agent and step: minus the ticks taken, minus W_DPS per second of DPS lost (moving, or out of range of its
spot), minus lambda * (log pi(a|o) - log BC(a|context)): the per-step KL penalty toward the behaviour-cloned model of
his movement. lambda = 0 is plain survival.

A run lives in <data>/runs/<tag>/: `pid`, `log.jsonl` (one line an iteration: the reward curve), `ckpt.pt` (resumed
from when present), `policy.npz` (numpy weights for the evaluator) and `summary.json` (wall time, steps a second,
peak VRAM). It stops cleanly, checkpointing first, when <data>/STOP or <run>/STOP appears.

It runs on the CPU unless asked for `cuda` explicitly: the GPU is used only on the owner's go. On CUDA, Torch's
caching allocator is capped with torch.cuda.set_per_process_memory_fraction so the run lives beside the live chat
model; the CUDA context itself (about 0.3-0.5 GB) is not covered by that cap.
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

import numpy as np
import torch
from torch import nn

from . import arena as A
from . import fidelity as F
from . import policy_env as P
from .torch_env import TorchEnv

GAMMA = 0.99
GAE_LAMBDA = 0.95
CLIP = 0.2
EPOCHS = 4
MINIBATCH = 16384
LR = 3e-4
ENT_COEF = 0.003
VF_COEF = 0.5
HIDDEN = 128
CKPT_EVERY = 10


def mlp(out: int) -> nn.Sequential:
    return nn.Sequential(nn.Linear(P.OBS_DIM, HIDDEN), nn.Tanh(), nn.Linear(HIDDEN, HIDDEN), nn.Tanh(),
                         nn.Linear(HIDDEN, out))


class Agent(nn.Module):
    def __init__(self):
        super().__init__()
        self.pi = mlp(P.N_ACT)
        self.vf = mlp(1)


def numpy_weights(agent: Agent) -> dict:
    return {k: v.detach().cpu().numpy() for k, v in agent.state_dict().items() if k.startswith("pi.")}


def pick_device(device: str) -> torch.device:
    """`cpu` or an explicit `cuda`; never chosen on its own."""
    dev = torch.device(device)
    if dev.type == "cuda":
        if not torch.cuda.is_available():
            raise SystemExit("--device cuda asked for, but no CUDA device is available")
        if dev.index is None:
            dev = torch.device("cuda", torch.cuda.current_device())
    elif dev.type != "cpu":
        raise SystemExit(f"unknown device {device!r}: cpu or cuda")
    return dev


def run_name(lam: float, seed: int, tag: str = "") -> str:
    return tag or f"lam{lam:g}-s{seed}"


def _stop_requested(data: Path, run: Path) -> bool:
    return (data / "STOP").exists() or (run / "STOP").exists()


def train(data: Path, *, lam: float, seed: int = 0, iterations: int = 200, envs: int = 512, device: str = "cpu",
          vram_gb: float = 2.0, threads: int = 4, tag: str = "", layouts: list[A.Layout] | None = None,
          bc: np.ndarray | None = None, ent_coef: float = ENT_COEF, log=print) -> int:
    data = Path(data)
    run = data / "runs" / run_name(lam, seed, tag)
    run.mkdir(parents=True, exist_ok=True)
    (run / "pid").write_text(str(os.getpid()), encoding="utf-8")
    torch.set_num_threads(threads)
    dev = pick_device(device)
    if dev.type == "cuda":
        total = torch.cuda.get_device_properties(dev).total_memory
        torch.cuda.set_per_process_memory_fraction(min(1.0, vram_gb * 1024 ** 3 / total), dev)
        torch.cuda.reset_peak_memory_stats(dev)
        log(f"GPU training on {torch.cuda.get_device_name(dev)}: allocator capped at {vram_gb:g} GB (the CUDA context"
            " comes on top); only with the owner's go")
    layouts = layouts if layouts is not None else A.layouts_from_pulls(F.load_annotated(data))
    pool = P.Pool.of(layouts)
    if bc is None:
        bc = np.load(data / "bc.npy")
    env = TorchEnv(pool, dev)
    bc_t = torch.as_tensor(bc, dtype=torch.float32, device=dev)
    torch.manual_seed(seed)
    agent = Agent().to(dev)
    opt = torch.optim.Adam(agent.parameters(), lr=LR, eps=1e-5)
    gen = torch.Generator(device=dev)
    gen.manual_seed(seed)
    start_it = 0
    ckpt = run / "ckpt.pt"
    if ckpt.exists():
        state = torch.load(ckpt, map_location=dev, weights_only=False)
        agent.load_state_dict(state["agent"])
        opt.load_state_dict(state["opt"])
        gen.set_state(state["gen"].cpu())
        start_it = state["iteration"]
        log(f"resumed {run.name} at iteration {start_it}")
    meta = {"lam": lam, "seed": seed, "envs": envs, "device": str(dev), "vram_cap_gb": vram_gb, "threads": threads,
            "obs_dim": P.OBS_DIM, "hidden": HIDDEN, "steps": P.STEPS, "w_dps": P.W_DPS, "ent_coef": ent_coef}
    (run / "meta.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")

    def save(it: int) -> None:
        torch.save({"agent": agent.state_dict(), "opt": opt.state_dict(), "gen": gen.get_state(), "iteration": it},
                   run / "ckpt.tmp")
        os.replace(run / "ckpt.tmp", ckpt)
        np.savez(run / "policy.npz", **numpy_weights(agent))

    wall0 = time.time()
    steps_done = 0
    it = start_it
    stopped = False
    with open(run / "log.jsonl", "a", encoding="utf-8") as logf:
        while it < iterations:
            if _stop_requested(data, run):
                stopped = True
                break
            t0 = time.time()
            obs = env.reset(envs, gen)
            b, n = envs, env.n
            buf_obs = torch.zeros(P.STEPS, b * n, P.OBS_DIM, device=dev)
            buf_act = torch.zeros(P.STEPS, b * n, dtype=torch.long, device=dev)
            buf_logp = torch.zeros(P.STEPS, b * n, device=dev)
            buf_val = torch.zeros(P.STEPS, b * n, device=dev)
            buf_rew = torch.zeros(P.STEPS, b * n, device=dev)
            buf_kl = torch.zeros(P.STEPS, b * n, device=dev)
            mask = env.s["alive"].reshape(-1).float()
            with torch.no_grad():
                for s in range(P.STEPS):
                    flat = obs.reshape(b * n, -1)
                    logits = agent.pi(flat)
                    dist = torch.distributions.Categorical(logits=logits)
                    act = torch.multinomial(dist.probs, 1, generator=gen)[:, 0]
                    logp = dist.log_prob(act)
                    ctx = env.context().reshape(-1)
                    pen = logp - bc_t[ctx, act]
                    buf_obs[s], buf_act[s], buf_logp[s] = flat, act, logp
                    buf_val[s] = agent.vf(flat)[:, 0]
                    buf_kl[s] = pen
                    obs, r_env, taken, done = env.step(act.reshape(b, n))
                    buf_rew[s] = r_env.reshape(-1)
                rewards = buf_rew - lam * buf_kl
                adv = torch.zeros_like(rewards)
                last = torch.zeros(b * n, device=dev)
                for s in reversed(range(P.STEPS)):
                    nxt = buf_val[s + 1] if s + 1 < P.STEPS else torch.zeros_like(last)
                    delta = rewards[s] + GAMMA * nxt - buf_val[s]
                    last = delta + GAMMA * GAE_LAMBDA * last
                    adv[s] = last
                ret = adv + buf_val
            t_roll = time.time() - t0
            keep = mask.bool().repeat(P.STEPS)
            f_obs = buf_obs.reshape(-1, P.OBS_DIM)[keep]
            f_act, f_logp = buf_act.reshape(-1)[keep], buf_logp.reshape(-1)[keep]
            f_adv, f_ret = adv.reshape(-1)[keep], ret.reshape(-1)[keep]
            f_adv = (f_adv - f_adv.mean()) / (f_adv.std() + 1e-8)
            total = f_obs.shape[0]
            clipfrac, approx_kl, ent_sum, nb = 0.0, 0.0, 0.0, 0
            for _ in range(EPOCHS):
                perm = torch.randperm(total, device=dev, generator=gen)
                for i in range(0, total, MINIBATCH):
                    idx = perm[i:i + MINIBATCH]
                    logits = agent.pi(f_obs[idx])
                    dist = torch.distributions.Categorical(logits=logits)
                    newlogp = dist.log_prob(f_act[idx])
                    ratio = torch.exp(newlogp - f_logp[idx])
                    a = f_adv[idx]
                    pg = -torch.min(ratio * a, torch.clamp(ratio, 1 - CLIP, 1 + CLIP) * a).mean()
                    v = agent.vf(f_obs[idx])[:, 0]
                    vl = ((v - f_ret[idx]) ** 2).mean()
                    ent = dist.entropy().mean()
                    loss = pg + VF_COEF * vl - ent_coef * ent
                    opt.zero_grad(set_to_none=True)
                    loss.backward()
                    nn.utils.clip_grad_norm_(agent.parameters(), 0.5)
                    opt.step()
                    with torch.no_grad():
                        clipfrac += ((ratio - 1).abs() > CLIP).float().mean().item()
                        approx_kl += (f_logp[idx] - newlogp).mean().item()
                        ent_sum += ent.item()
                        nb += 1
            it += 1
            agents = mask.sum().item()
            steps_done += b * n * P.STEPS
            row = {"it": it, "env_return": (buf_rew.sum(0) * mask).sum().item() / agents,
                   "kl_per_step": ((buf_kl * mask).sum() / (agents * P.STEPS)).item(),
                   "return": ((rewards.sum(0)) * mask).sum().item() / agents,
                   "hits_per_agent": (env.s["hits"].reshape(-1) * mask).sum().item() / agents,
                   "moving_s_per_agent": (env.s["moving_s"].reshape(-1) * mask).sum().item() / agents,
                   "away_s_per_agent": (env.s["away_s"].reshape(-1) * mask).sum().item() / agents,
                   "entropy": ent_sum / max(nb, 1), "approx_kl": approx_kl / max(nb, 1),
                   "clipfrac": clipfrac / max(nb, 1), "rollout_s": round(t_roll, 3),
                   "iter_s": round(time.time() - t0, 3),
                   "agent_steps_per_s": round(b * n * P.STEPS / max(time.time() - t0, 1e-9))}
            if dev.type == "cuda":
                row["vram_peak_mb"] = round(torch.cuda.max_memory_allocated(dev) / 2 ** 20, 1)
            logf.write(json.dumps(row) + "\n")
            logf.flush()
            if it % CKPT_EVERY == 0 or it == iterations:
                save(it)
            if it % 5 == 0 or it == start_it + 1:
                log(f"{run.name} it {it}: hits/agent {row['hits_per_agent']:.3f}"
                    f" moving {row['moving_s_per_agent']:.2f}s"
                    f" env {row['env_return']:.3f} kl {row['kl_per_step']:.3f} ent {row['entropy']:.2f}"
                    f" {row['agent_steps_per_s']:.0f} agent-steps/s")
    save(it)
    summary = {"run": run.name, "iterations": it, "stopped": stopped, "wall_s": round(time.time() - wall0, 1),
               "agent_steps": steps_done, "agent_steps_per_s": round(steps_done / max(time.time() - wall0, 1e-9)),
               "device": str(dev)}
    if dev.type == "cuda":
        summary["vram_peak_allocated_mb"] = round(torch.cuda.max_memory_allocated(dev) / 2 ** 20, 1)
        summary["vram_peak_reserved_mb"] = round(torch.cuda.max_memory_reserved(dev) / 2 ** 20, 1)
    prev = run / "summary.json"
    if prev.exists():
        old = json.loads(prev.read_text(encoding="utf-8"))
        summary["wall_s_total"] = round(old.get("wall_s_total", old.get("wall_s", 0)) + summary["wall_s"], 1)
    (run / "summary.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
    (run / "pid").unlink(missing_ok=True)
    log(json.dumps(summary))
    return 0
