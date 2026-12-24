"""Bar B1, before best-of-three may ship: what three drafts at once cost over one, on the live model and
the requests it was really sent (bench_prompts.jsonl of an export).

A draft that waits for the slowest of three is capped as the mind will cap it: `tail_ms` after the
first is ready, it takes what there is. Ollama keeps a slot's last prompt and answers the same one
again faster, so one and three drafts are asked for different prompts, half the list apart, in turn.

A request that fails has no time, and any stand-in for one could help either side of the bar. So a bench
with a single failed request has measured nothing: it neither passes nor fails, and is run again."""
import json
import math
import os
import time
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .files import Refused, check_out, read_jsonl
from .ollama import Ollama, OllamaError

BENCH_P50_DELTA_MS = 1000
BENCH_P90_SLACK_MS = 1500
TIMEOUT_S = 60


def _at(share: float, times: Sequence[float]) -> float:
    return sorted(times)[math.ceil(share * len(times)) - 1]


def judge(one: Sequence[float], many: Sequence[float], capped: Sequence[float], *, n: int) -> dict:
    """The milliseconds of a turn with one draft, with all of `n`, and with the tail cap."""
    single = {"p50_ms": _at(0.50, one), "p90_ms": _at(0.90, one)}
    wide = {"p50_ms": _at(0.50, many), "p90_ms": _at(0.90, many), "p90_capped_ms": _at(0.90, capped)}
    return {"n1": single, f"n{n}": wide,
            "passed": (wide["p50_ms"] - single["p50_ms"] <= BENCH_P50_DELTA_MS
                       and wide["p90_capped_ms"] <= single["p90_ms"] + BENCH_P90_SLACK_MS)}


def run(prompts: Path, *, ollama: str, model: str, n: int = 3, tail_ms: int = 1500, out: Path,
        emit: Callable[[dict], object], think: bool | None = False) -> dict:
    """The bench's result, also written to `out`; `passed` and the times are None when a request failed, and
    `failed` counts those. OllamaError when not even the first gets an answer. `think` goes along as the export's preset.json has
    it: a model that thinks by default would otherwise be timed thinking."""
    rows, target = read_jsonl(prompts), check_out(out)
    if not rows:
        raise Refused("no_prompts")
    server = Ollama(ollama, timeout=TIMEOUT_S)
    one, many, capped, failed = [], [], [], 0
    with ThreadPoolExecutor(n) as pool:
        def drafts(row: dict, seeds: Sequence[int | None]) -> list[float | None]:
            began = time.perf_counter()

            def draft(seed: int | None) -> float | None:
                options = row["options"] if seed is None else {**row["options"], "seed": seed}
                try:
                    server.chat(model, row["messages"], options=options, think=think)
                except OllamaError:
                    return None
                return (time.perf_counter() - began) * 1000
            return list(pool.map(draft, seeds))

        target.unlink(missing_ok=True)      # an earlier result does not stand for this run
        emit({"type": "loaded", "prompts": len(rows)})
        # loads the model, so the first prompt is not timed with that
        server.chat(model, [{"role": "user", "content": "hi"}], options=rows[0]["options"], think=think)
        for i, row in enumerate(rows):
            alone = drafts(row, [None])
            times = drafts(rows[(i + len(rows) // 2) % len(rows)], range(1, n + 1))
            failed += (alone + times).count(None)
            if not failed:
                one += alone
                many.append(max(times))
                capped.append(min(max(times), min(times) + tail_ms))
            emit({"type": "step", "step": i + 1, "of": len(rows), "failed": failed})
    measured = {"n1": None, f"n{n}": None, "passed": None} if failed else judge(one, many, capped, n=n)
    result = {**measured, "prompts": len(rows), "failed": failed, "tail_ms": tail_ms}
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(target.name + ".new")
    tmp.write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8")
    os.replace(tmp, target)
    flat = {f"{arm}_{k}": v for arm in ("n1", f"n{n}") for k, v in (result[arm] or {}).items()}
    passed = {} if failed else {"passed": int(result["passed"])}
    emit({"type": "eval", **flat, **passed, "failed": failed, "prompts": len(rows)})
    return result
