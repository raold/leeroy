"""A stand-in phase process for tests and the rehearsal (stdlib only, loads nothing on the GPU).

`python -m leeroy_mind.gputrain.fake_trainer --steps N --every-ms M [--checkpoint-every K] [--fail CODE]
[--nan-at K] [--hang] [--child] [--exit-early]` writes one JSON event per line on stdout: `loaded`, then
`step` (and a `checkpoint` every K steps), then `done` (or `error` for --fail, which also exits 1).
--child starts a sleeping grandchild before `loaded` and reports its pid there (child_pid); --hang never ends after `loaded`; --nan-at K makes
step K's loss NaN; --exit-early exits 0 right after `loaded`, with no `done`."""
import argparse
import json
import subprocess
import sys
import time

DIGEST = "ab" * 32


def emit(event: dict) -> None:
    sys.stdout.write(json.dumps(event) + "\n")
    sys.stdout.flush()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--steps", type=int, default=3)
    ap.add_argument("--every-ms", type=int, default=10)
    ap.add_argument("--checkpoint-every", type=int, default=0)
    ap.add_argument("--fail")
    ap.add_argument("--nan-at", type=int, default=0)
    ap.add_argument("--hang", action="store_true")
    ap.add_argument("--child", action="store_true")
    ap.add_argument("--exit-early", action="store_true")
    a = ap.parse_args(argv)
    loaded = {"type": "loaded", "load_s": 0.01}
    if a.child:
        child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(600)"], stdin=subprocess.DEVNULL,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        loaded["child_pid"] = child.pid
    emit(loaded)
    if a.exit_early:
        return 0
    if a.hang:
        while True:
            time.sleep(60)
    for step in range(1, a.steps + 1):
        time.sleep(a.every_ms / 1000)
        emit({"type": "step", "step": step, "loss": float("nan") if step == a.nan_at else 1.0 / step})
        if a.nan_at == step:
            time.sleep(60)  # the reader ends it
        if a.checkpoint_every and step % a.checkpoint_every == 0:
            emit({"type": "checkpoint", "step": step, "path": f"ckpt-{step}"})
        if a.fail and step == a.steps:
            break
    if a.fail:
        print("fake trainer failing", file=sys.stderr, flush=True)
        emit({"type": "error", "code": a.fail})
        return 1
    emit({"type": "done", "outputs": {"model.bin": DIGEST}, "metrics": {"loss": 1.0 / max(a.steps, 1)}})
    return 0


if __name__ == "__main__":
    sys.exit(main())
