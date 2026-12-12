"""Reading a session: comparisons from the study's records, self-agreement, can't-tell rate, control statistics.

Pure Python. Trials are plain dicts {number, params, attrs}; preferences are (better, worse) trial numbers as optuna
stores them; skipped is a set of trial numbers. A comparison is one challenger against the trial it was shown with.
Winner is the trial number, "tie" (can't tell: a card was skipped with no preference between them), or None (open).
"""

from __future__ import annotations

import math
from dataclasses import dataclass


@dataclass
class Comparison:
    challenger: int
    opponent: int
    winner: int | str | None
    tag: str  # "main", "repeat", "control", "validate"


def comparisons(trials: list[dict], prefs: list[tuple[int, int]], skipped: set[int], retired: set[int] = frozenset()):
    prefset = set(prefs)
    out = []
    for t in trials:
        a = t["attrs"]
        for o in a.get("vs", []):
            c = t["number"]
            if (c, o) in prefset:
                w: int | str | None = c
            elif (o, c) in prefset:
                w = o
            elif c in skipped or (o in skipped and o not in retired):
                w = "tie"
            else:
                w = None
            out.append(Comparison(c, o, w, a.get("tag", "main")))
    return out


def _orig(trials_by_no: dict[int, dict], n: int) -> int:
    return trials_by_no[n]["attrs"].get("orig", n)


def self_agreement(trials: list[dict], comps: list[Comparison]) -> dict:
    """Each repeat comparison against the comparison of the same two original trials."""
    by_no = {t["number"]: t for t in trials}
    first = {}
    for c in comps:
        if c.tag == "main" and c.winner is not None:
            first.setdefault(frozenset((_orig(by_no, c.challenger), _orig(by_no, c.opponent))), c)
    n = agree = 0
    for c in comps:
        if c.tag != "repeat" or c.winner is None:
            continue
        key = frozenset((_orig(by_no, c.challenger), _orig(by_no, c.opponent)))
        prior = first.get(key)
        if prior is None:
            continue
        w_now = "tie" if c.winner == "tie" else _orig(by_no, c.winner)
        w_then = "tie" if prior.winner == "tie" else _orig(by_no, prior.winner)
        n += 1
        agree += w_now == w_then
    return {"repeats": n, "agree": agree, "rate": agree / n if n else None}


def tie_rate(comps: list[Comparison], tags=("main", "repeat", "control", "validate")) -> dict:
    sel = [c for c in comps if c.tag in tags and c.winner is not None]
    ties = sum(c.winner == "tie" for c in sel)
    return {"answered": len(sel), "cant_tell": ties, "rate": ties / len(sel) if sel else None}


def binom_two_sided(k: int, n: int, p: float = 0.5) -> float:
    if n == 0:
        return 1.0
    pk = math.comb(n, k) * p**k * (1 - p) ** (n - k)
    return min(1.0, sum(math.comb(n, i) * p**i * (1 - p) ** (n - i) for i in range(n + 1)
                        if math.comb(n, i) * p**i * (1 - p) ** (n - i) <= pk + 1e-12))


def control_stats(trials: list[dict], comps: list[Comparison]) -> dict:
    """His own movement against a bot's: how often he picked his."""
    by_no = {t["number"]: t for t in trials}
    his = bot = tie = 0
    for c in comps:
        if c.tag != "control" or c.winner is None:
            continue
        if c.winner == "tie":
            tie += 1
        elif by_no[c.winner]["attrs"].get("kind") == "his":
            his += 1
        else:
            bot += 1
    decided = his + bot
    return {"pairs": his + bot + tie, "picked_his": his, "picked_bot": bot, "cant_tell": tie,
            "p_two_sided": binom_two_sided(his, decided) if decided else None}


def validate_stats(trials: list[dict], comps: list[Comparison]) -> dict:
    """The posterior's best setting against the defaults, shown as fresh pairs after the session."""
    by_no = {t["number"]: t for t in trials}
    best = default = tie = 0
    for c in comps:
        if c.tag != "validate" or c.winner is None:
            continue
        if c.winner == "tie":
            tie += 1
        elif by_no[c.winner]["attrs"].get("kind") == "best":
            best += 1
        else:
            default += 1
    n = best + default + tie
    return {"pairs": n, "best_won": best, "default_won": default, "cant_tell": tie,
            "rate": best / n if n else None}


def verdict(agreement: dict, ties: dict, validation: dict, cv: dict | None = None) -> dict:
    """Keep needs at least 70% self-agreement and the best setting beating the defaults in at least 75% of the
    validation pairs; kill is under 70% self-agreement or over 50% can't-tell. Missing data gives 'open'."""
    a, t, v = agreement["rate"], ties["rate"], validation["rate"]
    if (a is not None and a < 0.70) or (t is not None and t > 0.50):
        return {"verdict": "kill", "why": f"self-agreement {a}, can't-tell {t}"}
    if a is None or v is None:
        return {"verdict": "open", "why": "no repeats answered yet" if a is None else "no validation block yet"}
    if a >= 0.70 and v >= 0.75:
        return {"verdict": "keep", "why": f"self-agreement {a:.2f}, best beat defaults in {v:.2f}"}
    return {"verdict": "neither", "why": f"self-agreement {a:.2f}, best beat defaults in {v:.2f} (needs 0.75)"}
