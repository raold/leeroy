TIMEOUT_S = 60


def judge(one, three, capped, *, n):
    return {"passed": None}


def run(prompts, *, ollama, model, n=3, tail_ms=1500, out, emit, think=False):
    return {"n1": {"p50_ms": 0, "p90_ms": 0}, "n3": {"p50_ms": 0, "p90_ms": 0, "p90_capped_ms": 0}, "passed": None,
            "failed": 0}
