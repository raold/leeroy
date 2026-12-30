"""The night stage `turing` (reflection model, after `forget`), attached only with
`[turing] enabled = true` at the mind's start. Units, each its own transaction:

- `stylo`: part A over the `days` before the night's end, read on a read-only connection in a
  worker thread; writes each family's turing_night row.
- `plan`: the night's forced-choice pairs (pairs.plan_pairs: `turing_pairs` test pairs and
  CONTROL_PAIRS controls) and its labelled examples, saved in meta `turing:pairs:<night>` so a
  resumed run judges the same ones. A member line or draft judged on an earlier night is never
  judged again.
- `baseline`: while turing_pair holds no baseline that counts (store.has_baseline: complete but
  for at most 2 failed units, and scored on a night whose controls held), up to
  `turing_baseline_pairs` (40) test pairs from
  the fortnight before the typing texture (pairs.BASELINE_FROM..BASELINE_TO), saved in meta
  `turing:baseline:<night>` (an empty list when the night planned none).
- `p1`..`pN` and `b1`..`bN`: one pair each, asked in both orders (two judge calls); writes its
  turing_pair row.

`turing_pairs` is `[turing] pairs` (default 40, 0: no judge calls at all); the night's budget
may lower it and then the baseline's size (degrade step `turing`, neither under 20); each pair
unit counts two calls. A judge call that fails is its unit's failure and the unit is tried again
on a resumed run; the owner's GPU pause stops the night as any stage's would. The retired window
judge's units (`w1`..) are no longer planned. Logs carry the night, unit, kind and counts, never
text."""
import asyncio
import json
import sqlite3
import threading
from pathlib import Path

from leeroy_mind.logs import log
from leeroy_mind.nightly.budget import register_counter
from leeroy_mind.nightly.llm import ReflectionError

from . import judge, pairs, store, stylo
from .config import load
from .corpus import names_by_guid, persona_names, read_lines, tables

STAGE = "turing"
AFTER = "forget"


def attach(runner, data_dir) -> bool:
    cfg = load(Path(data_dir) / "mind.toml")
    if not cfg.enabled:
        return False
    runner.add_stage(STAGE, make_stage(cfg), after=AFTER, model="reflection")
    from .panel import attach_panel
    attach_panel(runner, data_dir)  # the model-free panel (panel.py), after `threads`
    log("turing_attached", pairs=cfg.pairs, days=cfg.days)
    return True


def _cfg(ctx):
    key = "turing:cfg"
    if key not in ctx._memo:
        ctx._memo[key] = load(Path(ctx.settings.data_dir) / "mind.toml")
    return ctx._memo[key]


def _saved(ctx, key: str) -> list[pairs.Pair] | None:
    """The pairs saved under `key` for tonight, or None when none were saved."""
    value = ctx.store.get_meta(key + ctx.night)
    if value is None:
        return None
    try:
        return [pairs.from_json(p) for p in json.loads(value)["pairs"]]
    except (ValueError, TypeError, KeyError, IndexError):
        return []


def count(ctx) -> int:
    """Pair units left tonight, two judge calls each: the saved plans' units not done; before
    the plan, the test pairs and the controls; before the baseline is planned, its pairs while
    none is stored."""
    if not _cfg(ctx).enabled:
        return 0
    n = max(0, int(ctx.settings.turing_pairs))
    base = max(0, int(ctx.settings.turing_baseline_pairs)) if n else 0
    total = 0
    for key, unit, fresh in ((store.PAIRS_KEY, "plan", n + pairs.CONTROL_PAIRS if n else 0),
                             (store.BASELINE_KEY, "baseline", base)):
        saved = _saved(ctx, key)
        if saved is not None:
            total += sum(not ctx.done(STAGE, p.unit) for p in saved)
        elif fresh and not ctx.done(STAGE, unit):
            if unit == "baseline":
                with ctx.store.transaction():  # reads only, as the other counters do
                    if store.has_baseline(ctx.store.conn):
                        continue
            total += fresh
    return total


register_counter(STAGE, count)


def his_names(ident) -> tuple[str, ...]:
    """His names as members may write them (masked in what the judge reads; never shown)."""
    return tuple(dict.fromkeys(n for n in (ident.called, ident.character_name, ident.nickname,
                                           ident.real_name) if n and n.strip()))


async def _read(ctx, question, *, stop: threading.Event | None = None):
    """question(conn) on a fresh read-only connection in a worker thread; the store's own
    connection when it has no file (an in-memory test database). A cancel does not end the thread:
    it sets `stop`, for a question that looks at it."""
    with ctx.store.transaction():
        path = ctx.store.conn.execute("PRAGMA database_list").fetchone()[2]
    if not path:
        return question(ctx.store.conn)

    def go():
        conn = sqlite3.connect(f"{Path(path).resolve().as_uri()}?mode=ro", uri=True, timeout=5.0)
        try:
            return question(conn)
        finally:
            conn.close()
    try:
        return await asyncio.to_thread(go)
    except asyncio.CancelledError:
        if stop:
            stop.set()
        raise


def make_stage(cfg):
    async def stage_turing(ctx) -> None:
        human, names = ctx.human, his_names(ctx.ident)
        end = min(ctx.window[1], ctx.clock.now())
        seed = f"turing|{ctx.night}"
        tz = ctx.tz
        if not ctx.done(STAGE, "stylo"):
            try:
                result = await _read(ctx, lambda conn: stylo.compute(
                    conn, human=human, end=end, days=cfg.days, tz=tz, his_names=names, seed=seed))
            except Exception:  # its unit's failure only; the message never carries text
                ctx.fail(STAGE, "stylo", ValueError("turing_stylo_failed"))
            else:
                def write_stylo(s):
                    store.put_stylo(s.conn, ctx.night, result, now=ctx.clock.now())
                if ctx.commit(STAGE, "stylo", write_stylo):
                    for family, r in result["families"].items():
                        log("turing_stylo", night=ctx.night, family=family, status=r["status"],
                            auc=r["auc"], human=r["human_lines"], members=r["member_lines"])
        n = max(0, int(ctx.settings.turing_pairs))
        start = end - cfg.days * 86400
        if ctx.done(STAGE, "plan"):
            tonight, examples = _saved(ctx, store.PAIRS_KEY) or [], _examples(ctx)
        else:
            def choose(conn):
                lines = read_lines(conn, human=human, start=start - pairs.SEGMENT_GAP_S, end=end)
                drafts = pairs.read_drafts(conn, human=human, start=start, end=end)
                planned = pairs.plan_pairs(lines, drafts, seed=seed + "|plan", tests=n,
                                           controls=pairs.CONTROL_PAIRS,
                                           used=store.judged_others(conn), start=start, end=end)
                flagged = []
                if "owner_flag" in tables(conn):
                    from leeroy_mind.signals.flags import flags
                    flagged = [f["ref"] for f in reversed(flags(conn, start=0, end=end))]
                return planned, pairs.pick_examples(lines, flagged, drafts, planned,
                                                    seed=seed + "|examples")
            try:
                tonight, examples = await _read(ctx, choose) if n else ([], [])
            except Exception:  # its unit's failure only; the message never carries text
                ctx.fail(STAGE, "plan", ValueError("turing_plan_failed"))
                return

            def write_plan(s):
                s.set_meta(store.PAIRS_KEY + ctx.night, json.dumps(
                    {"pairs": [pairs.to_json(p) for p in tonight], "examples": examples}))
            if not ctx.commit(STAGE, "plan", write_plan):
                return
            log("turing_pairs_plan", night=ctx.night, examples=len(examples),
                **{k: sum(p.kind == k for p in tonight) for k in ("test", "negative", "positive")})
        baseline = await _baseline(ctx, n, seed, {r for r, _ in examples})
        todo = [p for p in tonight + baseline if not ctx.done(STAGE, p.unit)]
        if not todo:
            return
        try:
            by_guid, aliases, shown_examples = await _read(ctx, lambda conn: (
                names_by_guid(conn, human=human, his=names), persona_names(conn),
                [(found[ref][0], person) for ref, person in examples
                 if (found := pairs.read_shown(conn, [ref], human=human)) is not None]))
        except Exception:
            ctx.fail(STAGE, "names", ValueError("turing_names_failed"))
            return
        owners = judge.name_owners(by_guid, human=human, his_names=names, aliases=aliases)
        pattern = judge.masking(owners)
        by_unit = {p.unit: p for p in todo}

        async def one(unit: str) -> None:
            pair = by_unit[unit]
            shown = await _read(ctx, lambda conn: pairs.read_shown(
                conn, pair.his.refs + pair.other.refs, human=human))
            first = second = score = None
            if shown is not None:
                sides = []
                for his_first in (True, False):
                    prompt = pairs.render_pair(
                        pair, text_of=lambda r: shown[r][0], times_of=lambda r: shown[r][1],
                        speaker_of=lambda r: shown[r][2], owners=owners, pattern=pattern,
                        his_first=his_first, examples=shown_examples)
                    try:
                        reply = await ctx.reasoner.json(pairs.SYSTEM_PAIRS, prompt,
                                                        pairs.response_schema())
                    except ReflectionError as err:  # the owner's GPU pause passes through untouched
                        raise ReflectionError("turing_pair_failed", fatal=err.fatal) from None
                    sides.append(pairs.side(pairs.pick(reply), his_first=his_first))
                score = pairs.score(*sides)
                first, second = (s_ or "invalid" for s_ in sides)

            def write(s):
                store.put_pair(s.conn, ctx.night, pair, first, second, score, now=ctx.clock.now())
            if ctx.commit(STAGE, unit, write):
                log("turing_pair", night=ctx.night, unit=unit, kind=pair.kind,
                    status="missing" if shown is None else "ok" if score is not None else "invalid",
                    first=first, second=second, score=score)
        await ctx.map_units(STAGE, list(by_unit), one)
        try:  # the units have committed: a failed read is logged with a code, never raised
            r = await _read(ctx, lambda conn: pairs.night_reading(conn.execute(
                "SELECT kind, conv, first, second, score FROM turing_pair WHERE night = ?",
                (ctx.night,)).fetchall()))
        except Exception:
            ctx.fail(STAGE, "night", ValueError("turing_pairs_night_failed"))
            return
        log("turing_pairs_night", night=ctx.night, status=r["status"], reason=r["reason"],
            tests=len(r["tests"]), drafts=r["negative"]["n"], drafts_share=r["negative"]["share"],
            position=r["position"]["share"], answers=r["position"]["n"])
    return stage_turing


def _examples(ctx) -> list[tuple[str, bool]]:
    try:
        saved = json.loads(ctx.store.get_meta(store.PAIRS_KEY + ctx.night) or "{}")
        return [(ref, bool(person)) for ref, person in saved.get("examples", [])]
    except (ValueError, TypeError, AttributeError):
        return []


async def _baseline(ctx, n: int, seed: str, avoid: set[str]) -> list[pairs.Pair]:
    """The baseline's pairs planned tonight (unit `baseline`): none when the judge is off, when
    turing_pair already holds a baseline that counts, or when its fortnight has no pair. No pair
    shows one of the night's example lines (the stretch is skipped, never spliced)."""
    if ctx.done(STAGE, "baseline"):
        return _saved(ctx, store.BASELINE_KEY) or []
    size = max(0, int(ctx.settings.turing_baseline_pairs))
    if not n or not size:
        return []
    human = ctx.human

    def choose(conn):
        if store.has_baseline(conn):
            return []
        lo, hi = pairs.baseline_window(ctx.tz)
        lines = read_lines(conn, human=human, start=lo - pairs.SEGMENT_GAP_S, end=hi)
        return pairs.as_baseline(pairs.plan_pairs(lines, {}, seed=seed + "|baseline", tests=size,
                                                  controls=0, start=lo, end=hi, avoid=avoid))
    try:
        planned = await _read(ctx, choose)
    except Exception:  # its unit's failure only; tonight's pairs still run
        ctx.fail(STAGE, "baseline", ValueError("turing_baseline_failed"))
        return []

    def write(s):
        s.set_meta(store.BASELINE_KEY + ctx.night,
                   json.dumps({"pairs": [pairs.to_json(p) for p in planned]}))
    if not ctx.commit(STAGE, "baseline", write):
        return []
    if planned:
        log("turing_baseline_plan", night=ctx.night, pairs=len(planned))
    return planned
