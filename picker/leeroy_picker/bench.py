"""Bar B1, before best-of-three may ship: what three drafts at once cost over one, on the live model and
the requests it was really sent (bench_prompts.jsonl of an export).

A draft that waits for the slowest of three is capped as the mind will cap it: `tail_ms` after the
first is ready, it takes what there is. Ollama keeps a slot's last prompt and answers the same one
again faster, so one and three drafts are asked for different prompts, half the list apart, in turn.

A request that fails has no time, and any stand-in for one could help either side of the bar. So a bench
stops at the first one and has measured nothing: it neither passes nor fails, and is run again. An answer
without a word in it came too soon: its turn is left out of the times, and when that is more than a few turns
(EMPTY_MAX) the bench has measured nothing either."""
import json
import math
import os
import time
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .files import Refused, check_out, read_jsonl
from .ollama import Ollama, OllamaError
from .text import spoken

BENCH_P50_DELTA_MS = 1000
BENCH_P90_SLACK_MS = 1500
TIMEOUT_S = 60
PROMPTS_MIN = 100   # an export has 200; p90 of a few turns says nothing
EMPTY_MAX = 0.02    # the share of turns that may be left out for an empty answer


def _at(share: float, times: Sequence[float]) -> float:
    return sorted(times)[math.ceil(share * len(times)) - 1]


def judge(one: Sequence[float], many: Sequence[float], capped: Sequence[float], *, n: int) -> dict:
    """The milliseconds of a turn with one draft, with all of `n`, and with the tail cap."""
    single = {"p50_ms": _at(0.50, one), "p90_ms": _at(0.90, one)}
    wide = {"p50_ms": _at(0.50, many), "p90_ms": _at(0.90, many), "p90_capped_ms": _at(0.90, capped)}
    return {"n1": single, f"n{n}": wide,
            "passed": (wide["p50_ms"] - single["p50_ms"] <= BENCH_P50_DELTA_MS
                       and wide["p90_capped_ms"] <= single["p90_ms"] + BENCH_P90_SLACK_MS)}


def forget(out: Path) -> Path:
    """`out` resolved, and no earlier result left there: it does not stand for a bench that cannot start."""
    target = check_out(out)
    target.unlink(missing_ok=True)
    return target


def run(prompts: Path, *, ollama: str, model: str, n: int = 3, tail_ms: int = 1500, out: Path,
        emit: Callable[[dict], object], think: bool | None = False) -> dict:
    """The bench's result, also written to `out`; `passed` and the times are None when nothing was measured:
    a request failed (`failed`) or too many turns had an empty answer (`empty`). OllamaError when not even
    the first request gets an answer. `think` goes along as the export's preset.json has it: a model that
    thinks by default would otherwise be timed thinking."""
    target = forget(out)
    if n < 2:
        raise Refused("bench_n")
    rows = read_jsonl(prompts)
    if len(rows) < PROMPTS_MIN:
        raise Refused("few_prompts")
    server = Ollama(ollama, timeout=TIMEOUT_S)
    one, many, capped, failed, empty, allowed = [], [], [], 0, 0, EMPTY_MAX * len(rows)
    with ThreadPoolExecutor(n) as pool:
        def drafts(row: dict, seeds: Sequence[int | None]) -> list[float | None]:
            """The milliseconds until each draft was there: None for a failed request, 0 for an empty answer."""
            began = time.perf_counter()

            def draft(seed: int | None) -> float | None:
                options = row["options"] if seed is None else {**row["options"], "seed": seed}
                try:
                    said = spoken(server.chat(model, row["messages"], options=options, think=think))
                except OllamaError:
                    return None
                return (time.perf_counter() - began) * 1000 if said else 0.0
            return list(pool.map(draft, seeds))

        emit({"type": "loaded", "prompts": len(rows)})
        # loads the model, so the first prompt is not timed with that
        server.chat(model, [{"role": "user", "content": "hi"}], options=rows[0]["options"], think=think)
        for i, row in enumerate(rows):
            times = drafts(row, [None])
            if None not in times:
                times += drafts(rows[(i + len(rows) // 2) % len(rows)], range(1, n + 1))
            failed = times.count(None)
            if not failed and all(times):
                one.append(times[0])
                many.append(max(times[1:]))
                capped.append(min(max(times[1:]), min(times[1:]) + tail_ms))
            elif not failed:
                empty += 1
            emit({"type": "step", "step": i + 1, "of": len(rows), "failed": failed, "empty": empty})
            if failed or empty > allowed:
                break
    measured = ({"n1": None, f"n{n}": None, "passed": None} if failed or empty > allowed
                else judge(one, many, capped, n=n))
    result = {**measured, "prompts": len(rows), "failed": failed, "empty": empty, "tail_ms": tail_ms}
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(target.name + ".new")
    tmp.write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8")
    os.replace(tmp, target)
    flat = {f"{arm}_{k}": v for arm in ("n1", f"n{n}") for k, v in (result[arm] or {}).items()}
    passed = {} if result["passed"] is None else {"passed": int(result["passed"])}
    emit({"type": "eval", **flat, **passed, "failed": failed, "empty": empty, "prompts": len(rows)})
    return result
