"""python -m leeroy_dojo.prefs: sample, session, report."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import analysis, pairs
from .knobs import DEFAULTS, KNOBS, LOW, describe

DATA = Path("F:/azerothcore/dojo-data/prefs")
PAGE = """<!doctype html><meta charset="utf-8"><title>replay pair</title>
<body style="background:#0b0d11;color:#cfd6e4;font:14px sans-serif;margin:16px">
<p>{note}</p><div style="display:flex;gap:16px;flex-wrap:wrap">{cells}</div></body>"""


def _page(path: Path, note: str, cells: list[tuple[str, str]]) -> None:
    html = "".join(f'<figure style="margin:0"><figcaption>{c}</figcaption><img src="{f}" width="640"></figure>'
                   for f, c in cells)
    path.write_text(PAGE.format(note=note, cells=html), encoding="utf-8")


def cmd_sample(a) -> int:
    out = a.out
    out.mkdir(parents=True, exist_ok=True)
    clip = pairs.main_clip(a.tg_db, a.seconds)
    pairs.save_clip(clip, out / "main_clip.json")
    view = pairs.clip_view(clip)
    far = dict(DEFAULTS, space_r=6.0, urgent_mu=1.0, normal_mu=3.0, offset_sd=0.3, face_rate=0.5, face_median=60)
    a_svg, fa = pairs.render_setting(clip, DEFAULTS, view)
    b_svg, fb = pairs.render_setting(clip, far, view)
    r_svg, fr = pairs.render_setting(clip, None, view)
    (out / "pair_defaults.svg").write_text(a_svg, encoding="utf-8")
    (out / "pair_extreme.svg").write_text(b_svg, encoding="utf-8")
    (out / "pair_raw.svg").write_text(r_svg, encoding="utf-8")
    _page(out / "pair.html", f"Same pull, same {clip.seconds:.0f} s, two settings. Left: defaults. Right: extreme.",
          [("pair_defaults.svg", "A: " + describe(DEFAULTS)), ("pair_extreme.svg", "B: " + describe(far))])
    print(json.dumps({"clip": {"pull": clip.pull, "context": clip.context, "members": len(clip.members)},
                      "metrics": {"defaults": fa.metrics, "extreme": fb.metrics, "raw": fr.metrics}}))
    found = pairs.control_pairs(a.tg_db_controls or a.tg_db, n=1)
    print(f"control candidates: {found.clean_pulls} of {found.his_pulls} pulls with him have a clean window")
    for p in found.pairs:
        (out / "control_a.svg").write_text(p.svg_a, encoding="utf-8")
        (out / "control_b.svg").write_text(p.svg_b, encoding="utf-8")
        (out / "control_key.json").write_text(json.dumps(p.key), encoding="utf-8")
        _page(out / "control.html", "Same pull, same window: in one clip one member is a person's recorded path, in "
              "the other a bot's. Nothing marks which.", [("control_a.svg", "A"), ("control_b.svg", "B")])
        print(f"control pair: {out / 'control.html'} (the answer key is control_key.json)")
    print(f"pair: {out / 'pair.html'}")
    return 0


def cmd_session(a) -> int:
    from .study import HOST, Session

    s = Session(a.data, a.tg_db, seed=a.seed, comparisons=a.comparisons, repeats=a.repeats, controls=a.controls,
                log=lambda m: print(m, flush=True), clip_db=a.clip_db)
    s.setup()
    if a.validate:
        outcome = s.prepare_validation()
        if outcome == "defaults_confirmed":
            print("validation: the posterior's best setting is the defaults; nothing to compare, defaults confirmed",
                  flush=True)
    print(f"dashboard on http://{HOST}:{a.port}/dashboard/  (127.0.0.1 only)", flush=True)
    for name in ("controls", "main", "validate"):
        if name in s.studies:
            print(f"  {name}: http://{HOST}:{a.port}/dashboard/studies/{s.study_id(name)}", flush=True)
    print("Ctrl+C stops it; everything is saved in", a.data, flush=True)
    s.run(a.port)
    return 0


def cmd_report(a) -> int:
    from .study import Session

    s = Session(a.data, a.tg_db, seed=a.seed, clip_db=a.clip_db, controls=0, repeats=a.repeats)
    s.setup()
    main_trials, main_prefs, main_ties = s.read(s.studies["main"])
    comps = analysis.comparisons(main_trials, main_prefs, main_ties)
    ctl_trials, ctl_prefs, ctl_ties = s.read(s.studies["controls"])
    ctl = analysis.comparisons(ctl_trials, ctl_prefs, ctl_ties)
    report = {"self_agreement": analysis.self_agreement(main_trials, comps),
              "cant_tell_main": analysis.tie_rate(comps), "controls": analysis.control_stats(ctl_trials, ctl),
              "cant_tell_controls": analysis.tie_rate(ctl)}
    outcome = s.studies["main"].user_attrs.get("validation_outcome")
    val = analysis.validate_stats([], [])
    if "validate" in {st.study_name for st in s.optuna.get_all_study_summaries(s.paths.storage_url)}:
        s.studies["validate"] = s._study("validate", fixed=True)
        vt, vp, vt_ties = s.read(s.studies["validate"])
        val = analysis.validate_stats(vt, analysis.comparisons(vt, vp, vt_ties))
    report["validation"] = val
    open_now = {name: sum(1 for c in cs if c.winner is None)
                for name, cs in (("main", comps), ("controls", ctl))}
    report["open_comparisons"] = open_now  # one is normal while a pair is on screen; more means Undo or a lost click
    report["validation_outcome"] = outcome
    params = {t["number"]: t["setting"] for t in main_trials if t["setting"]}
    decided = [p for p in main_prefs if p[0] in params and p[1] in params]
    cv = None
    if len(decided) >= 6:
        from .posterior import Posterior, cv_accuracy

        post = Posterior(params, decided)
        best, mb, md = post.best()
        report["best_setting"] = {k.name: round(best[k.name], 3) for k in KNOBS}
        report["best_mean_vs_default_mean"] = [round(mb, 3), round(md, 3)]
        orig = {t["number"]: t["attrs"].get("orig", t["number"]) for t in main_trials}
        cv = cv_accuracy(params, decided, orig)
        report["cv_held_out_pairs"] = cv
    report["verdict"] = analysis.verdict(report["self_agreement"], analysis.tie_rate(comps + ctl), val, cv, outcome,
                                         planned_repeats=s.repeats)
    report["note"] = ("controls are descriptive: with 5 pairs the smallest two-sided p is 0.0625; validation passes at "
                      "8 of 10 (a coin flip does that 5.5% of the time)")
    text = json.dumps(report, indent=2)
    (a.data / "report.json").write_text(text, encoding="utf-8")
    print(text)
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m leeroy_dojo.prefs")
    sub = p.add_subparsers(dest="command", required=True)

    def common(sp):
        sp.add_argument("--data", type=Path, default=DATA / "session")
        sp.add_argument("--tg-db", type=Path, help="a tg.db copy (read-only) with his pulls: the controls come from it")
        sp.add_argument("--clip-db", type=Path, help="a tg.db copy to cut the main clip from (default: --tg-db)")
        sp.add_argument("--seed", type=int, default=5)

    sm = sub.add_parser("sample", help="render one sample pair (and a control pair) as SVG files")
    sm.add_argument("--tg-db", type=Path, required=True)
    sm.add_argument("--tg-db-controls", type=Path, help="tg.db with his pulls for the control (default: --tg-db)")
    sm.add_argument("--out", type=Path, default=DATA / "sample")
    sm.add_argument("--seconds", type=float, default=pairs.CLIP_SECONDS)
    se = sub.add_parser("session", help="start the preference session (dashboard on 127.0.0.1)")
    common(se)
    se.add_argument("--port", type=int, default=8088)
    se.add_argument("--comparisons", type=int, default=24)
    se.add_argument("--repeats", type=int, default=5)
    se.add_argument("--controls", type=int, default=5)
    se.add_argument("--validate", action="store_true", help="add the best-against-defaults pairs (after the main run)")
    rp = sub.add_parser("report", help="print the posterior's best setting and the control statistics")
    common(rp)
    rp.add_argument("--repeats", type=int, default=5, help="repeats planned in the session (no verdict before they are in)")
    a = p.parse_args(argv)
    return {"sample": cmd_sample, "session": cmd_session, "report": cmd_report}[a.command](a)


if __name__ == "__main__":
    sys.exit(main())
