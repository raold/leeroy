"""Bar B1, before best-of-three may ship: what three drafts at once cost over one, on the live model and
the requests it was really sent (bench_prompts.jsonl of an export).

A draft that waits for the slowest of three is capped as the mind will cap it: `tail_ms` after the
first is ready, it takes what there is. Ollama keeps a slot's last prompt and answers the same one
again faster, so one and three drafts are asked for different prompts, half the list apart, in turn.

A request that fails has no time, and any stand-in for one could help either side of the bar: its turn is
left out of the times, and the bench does not pass, however good the others are. An answer without a word
in it came too soon: its turn is left out too, and with more than a few such drafts (EMPTY_MAX) nothing was
measured. After MEASURE_MAX_S no other turn begins, as a few timeouts could outlast the phase: the times are then
those of the turns there were, and the bench does not pass. None of that is an error, since the training that
follows needs nothing from here. It is one when the live model does not answer (FAILED_MAX, or FAILED_IN_ROW), as
the next phase asks the same one."""
import json
import math
import os
import time
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .files import Failed, Refused, check_out, read_jsonl
from .ollama import Ollama, OllamaError
from .public import FAILED_IN_ROW
from .text import spoken

BENCH_P50_DELTA_MS = 1000
BENCH_P90_SLACK_MS = 1500
TIMEOUT_S = 60
MEASURE_MAX_S = 25 * 60     # a run gives the phase 40 minutes, and its estimate is 10
PROMPTS_MIN = 100   # an export has 200; p90 of a few turns says nothing
EMPTY_MAX = 0.02    # the share of all drafts that may be empty
FAILED_MAX = 0.20   # and of all requests that may fail before the model counts as gone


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
    """The bench's result, also written to `out`. `passed` is None when a request failed (`failed`) or was never
    sent for want of time (`requests`), and the times are too when too many drafts were empty (`empty`); the last
    event has it only when it is true.
    Failed ("live_model_not_answering"), or OllamaError when not even the first request gets an answer.
    `think` goes along as the export's preset.json has it: a model that thinks by default would otherwise be
    timed thinking."""
    target = forget(out)
    if n < 2:
        raise Refused("bench_n")
    rows = read_jsonl(prompts)
    if len(rows) < PROMPTS_MIN:
        raise Refused("few_prompts")
    server = Ollama(ollama, timeout=TIMEOUT_S)
    one, many, capped, failed, empty, asked, in_row = [], [], [], 0, 0, 0, 0
    planned, gone, too_empty = (n + 1) * len(rows), False, False
    until = time.perf_counter() + MEASURE_MAX_S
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
            times = drafts(row, [None]) + drafts(rows[(i + len(rows) // 2) % len(rows)], range(1, n + 1))
            asked, failed, empty = asked + len(times), failed + times.count(None), empty + times.count(0.0)
            in_row = in_row + len(times) if times.count(None) == len(times) else 0
            if all(times):
                one.append(times[0])
                many.append(max(times[1:]))
                capped.append(min(max(times[1:]), min(times[1:]) + tail_ms))
            emit({"type": "step", "step": i + 1, "of": len(rows), "failed": failed, "empty": empty})
            gone, too_empty = failed > FAILED_MAX * planned or in_row >= FAILED_IN_ROW, empty > EMPTY_MAX * planned
            if gone or too_empty or time.perf_counter() > until:
                break
    measured = ({"n1": None, f"n{n}": None, "passed": None} if gone or too_empty or not one
                else judge(one, many, capped, n=n))
    if failed or asked < planned:
        measured["passed"] = None
    result = {**measured, "prompts": len(rows), "requests": asked, "failed": failed, "empty": empty, "tail_ms": tail_ms}
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(target.name + ".new")
    tmp.write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8")
    os.replace(tmp, target)
    flat = {f"{arm}_{k}": v for arm in ("n1", f"n{n}") for k, v in (result[arm] or {}).items()}
    emit({"type": "eval", **flat, **({"passed": 1} if result["passed"] else {}), "failed": failed, "empty": empty,
          "requests": asked, "prompts": len(rows)})
    if gone:
        raise Failed("live_model_not_answering")
    return result
