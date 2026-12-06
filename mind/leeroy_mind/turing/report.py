"""The stored nights in words and numbers: what `turing report` prints and the Lab's Turing panel
shows. Read only; a database without the tables reads as not set up. The judge's phrases come
only from windows on public channels (judge.public) and are cut short. The forced-choice judge's
nights (turing_pair) come under "pairs" once any is stored; the old window judge's numbers stay,
retired (uncalibrated)."""
import json
from datetime import datetime, timedelta

from .corpus import FAMILIES, FAMILY_LABELS, tables
from .judge import TELLS
from .pairs import BASELINE_FROM, BASELINE_TO, night_status, pair_rate
from .store import available
from .stylo import describe

PHRASES_PER_TELL = 3
TOP_TELLS = 6


def _cutoff(now: float, days: int) -> str:
    return (datetime.fromtimestamp(now).date() - timedelta(days=days)).isoformat()


def _json(value, default):
    try:
        out = json.loads(value) if value else default
    except (ValueError, TypeError):
        return default
    return out if isinstance(out, type(default)) else default


def judge_rates(speakers: int, correct: int, his: int, his_correct: int) -> dict:
    """The judge's scores on a 0.5-is-chance scale. Members are most of the speakers, so a judge
    that says "AI" to everyone gets a high raw accuracy; balanced accuracy, the mean of the
    members it called AI and the times it called him human, does not. None where a side is
    missing."""
    members = speakers - his
    caught = correct - his_correct
    members_ai = caught / members if members else None
    his_human = his_correct / his if his else None
    balanced = (members_ai + his_human) / 2 if members_ai is not None and his_human is not None else None
    return {"members": members, "members_ai": members_ai, "his_human": his_human,
            "balanced": balanced, "accuracy": correct / speakers if speakers else None}


def report(conn, *, now: float, days: int = 14) -> dict:
    if not available(conn):
        return {"available": False, "days": days, "families": []}
    since = _cutoff(now, days)
    rows = conn.execute(
        "SELECT night, family, status, human_lines, member_lines, sample, auc, auc_low, auc_high, "
        "features, judge_windows, judge_speakers, judge_correct, judge_his, judge_his_correct, tells "
        "FROM turing_night WHERE night >= ? ORDER BY night", (since,)).fetchall()
    phrases: dict[tuple[str, str], list[str]] = {}
    for family, value in conn.execute(
            "SELECT family, tells FROM turing_judgement WHERE night >= ? AND status='ok' "
            "ORDER BY night DESC, ts DESC", (since,)):
        for t in _json(value, []):
            if (isinstance(t, dict) and t.get("phrase") and t.get("truth") == "bot"
                    and t.get("judged") == "bot" and t.get("code") in TELLS):
                kept = phrases.setdefault((family, t["code"]), [])
                if len(kept) < PHRASES_PER_TELL and t["phrase"] not in kept:
                    kept.append(t["phrase"])
    out = []
    for family in FAMILIES:
        mine = [r for r in rows if r[1] == family]
        if not mine:
            continue
        points, caught = [], {}
        totals = {"speakers": 0, "correct": 0, "his": 0, "his_correct": 0, "windows": 0}
        latest = None
        for (night, _, status, human, member, sample, auc, low, high, feats, windows, speakers,
             correct, his, his_correct, tells) in mine:
            rates = judge_rates(speakers, correct, his, his_correct)
            points.append({"night": night, "auc": auc, "low": low, "high": high,
                           "judge": rates["balanced"], "members_ai": rates["members_ai"],
                           "his_human": rates["his_human"], "speakers": speakers})
            totals["speakers"] += speakers
            totals["correct"] += correct
            totals["his"] += his
            totals["his_correct"] += his_correct
            totals["windows"] += windows
            for code, n in _json(tells, {}).get("caught", {}).items():
                if code in TELLS and isinstance(n, int):
                    caught[code] = caught.get(code, 0) + n
            if status is not None:
                features = [f for f in _json(feats, []) if isinstance(f, dict)]
                latest = {"night": night, "status": status, "human_lines": human,
                          "member_lines": member, "sample": sample, "auc": auc, "low": low,
                          "high": high, "features": [dict(f, words=describe(f)) for f in features]}
        rates = judge_rates(totals["speakers"], totals["correct"], totals["his"], totals["his_correct"])
        judge = dict(totals, **rates, his_accuracy=rates["his_human"])
        tells = [{"code": code, "label": TELLS[code], "count": n,
                  "phrases": phrases.get((family, code), [])}
                 for code, n in sorted(caught.items(), key=lambda kv: (-kv[1], kv[0]))[:TOP_TELLS]]
        out.append({"family": family, "label": FAMILY_LABELS[family], "points": points,
                    "latest": latest, "judge": judge, "tells": tells})
    data = {"available": True, "days": days, "families": out}
    forced = pairs_report(conn, since=since)
    if forced is not None:  # an install with none reads as before, for the Lab's panel too
        data["pairs"] = forced
    return data


def _rate(scored: list[tuple[str, float]], seed: str) -> dict:
    if not scored:
        return {"rate": None, "low": None, "high": None, "n": 0}
    rate, low, high = pair_rate(scored, seed=seed)
    return {"rate": rate, "low": low, "high": high, "n": len(scored)}


def _share(scored: list[tuple[str, float]]) -> dict:
    return {"rate": sum(s for _, s in scored) / len(scored) if scored else None, "n": len(scored)}


def pairs_report(conn, *, since: str) -> dict | None:
    """The forced-choice judge: each night since `since` (its test pairs' rate with a 95%
    interval, each control's share and the night's status), the test pairs of the valid nights
    pooled, the baseline and the pooled rate's change from it. A rate is the designated line's
    share picked as typed by a person; pairs with no usable answer are left out. None when
    nothing is stored."""
    if "turing_pair" not in tables(conn):
        return None
    by_night: dict[str, dict[str, list[tuple[str, float]]]] = {}
    for night, kind, conv, score in conn.execute(
            "SELECT night, kind, conv, score FROM turing_pair WHERE night >= ? AND kind != 'baseline' "
            "AND score IS NOT NULL ORDER BY night, unit", (since,)):
        by_night.setdefault(night, {}).setdefault(kind, []).append((conv, score))
    base = [(conv, score) for conv, score in conn.execute(
        "SELECT conv, score FROM turing_pair WHERE kind = 'baseline' AND score IS NOT NULL "
        "ORDER BY night, unit")]
    if not by_night and not base:
        return None
    nights, pooled = [], []
    for night, kinds in sorted(by_night.items()):
        neg, pos = _share(kinds.get("negative", [])), _share(kinds.get("positive", []))
        status = night_status(neg["rate"], pos["rate"])
        tests = kinds.get("test", [])
        nights.append({"night": night, "tests": _rate(tests, f"turing|pairs|{night}"),
                       "negative": neg, "positive": pos, "status": status})
        if status == "ok":
            pooled += tests
    pool = dict(_rate(pooled, "turing|pairs|pooled"),
                nights=sum(n["status"] == "ok" and n["tests"]["n"] > 0 for n in nights))
    baseline = _rate(base, "turing|pairs|baseline")
    delta = (pool["rate"] - baseline["rate"]
             if pool["rate"] is not None and baseline["rate"] is not None else None)
    return {"nights": nights, "pooled": pool, "baseline": baseline, "delta": delta}


def panel(conn, *, now: float, days: int = 14) -> dict:
    """The Lab's Turing panel: the same report."""
    return report(conn, now=now, days=days)


def _pct(value) -> str:
    return "n/a" if value is None else f"{100 * value:.0f}%"


def _auc(value, low, high) -> str:
    if value is None:
        return "n/a"
    band = f" (approx. {low:.2f}-{high:.2f})" if low is not None and high is not None else ""
    return f"{value:.2f}{band}"


_STATUS = {"ok": "valid", "invalid_controls": "invalid controls, not counted",
           "too_few": "too few controls, not counted"}


def _band(r: dict) -> str:
    if not r["n"]:
        return "n/a"
    return f"{_pct(r['rate'])} (95% {_pct(r['low'])}-{_pct(r['high'])}) in {r['n']} pairs"


def _of(r: dict, words: str, caught: bool = False) -> str:
    if not r["n"]:
        return f"{words}: none"
    return f"{words}{' caught' if caught else ''} {_pct(1 - r['rate'] if caught else r['rate'])} of {r['n']}"


def render_pairs(p: dict) -> list[str]:
    lines = ["Forced-choice judge: your line against a member's from the same private chat, asked "
             "in both orders. The rate is how often the member's line was picked as typed by a "
             "person: 50% means members read like you. A night counts only when its controls "
             "behave: her raw first drafts caught at least 70%, your line against your own "
             "40-60%."]
    for n in p["nights"]:
        lines.append(f"  {n['night']}  members picked as human {_band(n['tests'])}; "
                     f"{_of(n['negative'], 'raw drafts', caught=True)}; "
                     f"{_of(n['positive'], 'you against you')} ({_STATUS[n['status']]})")
    pool, base = p["pooled"], p["baseline"]
    lines.append(f"  Valid nights: members picked as human {_band(pool)} over {pool['nights']} "
                 "nights" if pool["n"] else "  No valid night yet: nothing to read as progress.")
    if base["n"]:
        change = (f"; valid nights since: {100 * p['delta']:+.0f} points"
                  if p["delta"] is not None else "")
        lines.append(f"  Before the typing texture (baseline, pairs from {BASELINE_FROM} to before "
                     f"{BASELINE_TO}): {_band(base)}{change}")
    return lines


def render_report(data: dict) -> str:
    if not data.get("available"):
        return ("Not set up yet: no Turing nights are stored. Turn on [turing] enabled in "
                "mind.toml; each night then writes one. `turing run` measures now.")
    lines = [f"Turing judge, the last {data['days']} days. AUC 0.50 means members read like you; "
             "1.00 means they are always told apart. The old blind judge's score is balanced "
             "accuracy (0.50 is chance): the mean of the members it called AI and the times it "
             "called you human; it is retired (uncalibrated) and kept for the record."]
    if data.get("pairs"):
        lines += [""] + render_pairs(data["pairs"])
    if not data["families"]:
        lines.append("No nights stored in that period.")
    for fam in data["families"]:
        lines += ["", fam["label"]]
        for p in fam["points"]:
            judge = (f"  old judge {_pct(p['judge'])} balanced ({p['speakers']} speakers)"
                     if p["speakers"] else "")
            lines.append(f"  {p['night']}  AUC {_auc(p['auc'], p['low'], p['high'])}{judge}")
        latest = fam["latest"]
        if latest is not None:
            if latest["status"] == "ok":
                lines.append(f"  Style tells on {latest['night']} ({latest['sample']} lines each):")
                lines += [f"    {f['words']}" for f in latest["features"]] or ["    none stand out"]
            else:
                lines.append(f"  {latest['night']}: not measured ({latest['status']}: "
                             f"{latest['human_lines']} of your lines, {latest['member_lines']} of theirs)")
        j = fam["judge"]
        if j["speakers"]:
            lines.append(f"  Old blind judge, retired (uncalibrated): {_pct(j['balanced'])} "
                         f"balanced accuracy in {j['windows']} windows: "
                         f"members called AI {_pct(j['members_ai'])} of {j['members']} times, "
                         f"you called human {_pct(j['his_human'])} of {j['his']} times "
                         f"(raw {_pct(j['accuracy'])}, which an always-AI judge would score "
                         f"{_pct(j['members'] / j['speakers'])}).")
        for t in fam["tells"]:
            quoted = "".join(f' "{p}"' for p in t["phrases"])
            lines.append(f"    {t['label']} ({t['count']}){quoted}")
    return "\n".join(lines)


def render_run(data: dict) -> str:
    """`turing run`: the stylometric part now, in words."""
    end = datetime.fromtimestamp(data["end"]).strftime("%Y-%m-%d %H:%M")
    lines = [f"Style distinguishability over the {data['days']} days to {end}. "
             "AUC 0.50 means members read like you; 1.00 means they are always told apart."]
    for family in FAMILIES:
        r = data["families"][family]
        lines += ["", f"{FAMILY_LABELS[family]}: {r['human_lines']} of your lines, "
                      f"{r['member_lines']} of theirs"]
        if r["status"] != "ok":
            lines.append(f"  not measured ({r['status']}: needs at least 30 of each)")
            continue
        lines.append(f"  AUC {_auc(r['auc'], r['low'], r['high'])} from {r['sample']} lines each, "
                     f"{r['groups']} conversation stretches")
        lines += [f"  {describe(f)}" for f in r["features"]] or ["  no single feature stands out"]
    return "\n".join(lines)
