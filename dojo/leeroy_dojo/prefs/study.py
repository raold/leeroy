"""The preference session: optuna-dashboard's preferential feedback page, with our replays as artifacts.

Three studies share one SQLite file and one dashboard on 127.0.0.1:
  controls  5 pairs: his own movement against a bot's (can he tell at all); fresh pairs, nothing is optimised.
  main      the tuning study: PreferentialGPSampler proposes settings; the first pair is defaults against the raw
            recording; some earlier pairs come back (same settings, order random) as the self-agreement repeats.
  validate  after main: the posterior's best setting against the defaults, a few fresh pairs.
The dashboard keeps the winner of a comparison on screen and brings a new challenger; this module generates them.
Skipping a card (the dashboard's skip button) is "can't tell"; skip both.
Needs the ``prefs`` extra (optuna, optuna-dashboard with torch) and CUDA_VISIBLE_DEVICES empty.
"""

from __future__ import annotations

import json
import os
import random
import threading
import time
from dataclasses import dataclass
from pathlib import Path

from . import analysis, pairs
from .knobs import DEFAULTS, KNOBS, LOW, Setting, clamp, from_unit, to_unit
from .traces import Clip

HOST = "127.0.0.1"
ARTIFACT_KEY = "replay"
MAIN_COMPARISONS = 24
MAIN_REPEATS = 5
CONTROL_PAIRS = 5
VALIDATE_PAIRS = analysis.VALIDATE_PAIRS
SAME_SETTING_UNIT = 0.05  # a best setting this close to the defaults (every knob, 0-1 scale) is the defaults
MIN_REPEAT_GAP = 4  # a repeat shows a comparison made at least this many comparisons ago


def _imports():
    os.environ.setdefault("CUDA_VISIBLE_DEVICES", "")
    import optuna
    import optuna.artifacts
    from optuna_dashboard import preferential, register_preference_feedback_component
    from optuna_dashboard.preferential._system_attrs import report_skip
    from optuna_dashboard.preferential.samplers.gp import PreferentialGPSampler

    return optuna, preferential, register_preference_feedback_component, report_skip, PreferentialGPSampler


class _Labels:
    """What the dashboard must not show (kind, tag, who a card was shown with, the knob values' names) lives here, in
    the session folder; the trials carry only an opaque artifact id and unit-scale parameters k0..k5."""

    def __init__(self, path: Path):
        self.path = path
        self._data: dict[str, dict] = {}
        if path.exists():
            self._data = json.loads(path.read_text(encoding="utf-8"))

    def get(self, study: str, number: int) -> dict:
        return self._data.get(f"{study}:{number}", {})

    def state(self, study: str) -> dict:
        return self._data.get(f"{study}:state", {})

    def update(self, study: str, number: int | str, **attrs) -> None:
        self._data.setdefault(f"{study}:{number}", {}).update(attrs)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self._data), encoding="utf-8")
        tmp.replace(self.path)


def repeat_schedule(target: int, repeats: int, seed) -> list[int]:
    """`repeats` comparison indices in [MIN_REPEAT_GAP + 2, target), at least 3 apart; exactly `repeats` of them for
    every seed (a random choice among all feasible schedules), or ValueError when the budget cannot hold them."""
    first = MIN_REPEAT_GAP + 2
    room = target - first - 2 * (repeats - 1)  # positions left once each repeat reserves its 2 spacer slots
    if repeats < 0 or room < repeats:
        raise ValueError(f"{repeats} repeats do not fit {target} comparisons at 3 apart from index {first}")
    picks = sorted(random.Random(seed).sample(range(room), repeats))
    return [first + p + 2 * i for i, p in enumerate(picks)]


def unit_params(setting: Setting) -> dict:
    return {f"k{i}": u for i, u in enumerate(to_unit(setting))}


def setting_of(params: dict) -> Setting:
    return from_unit([params[f"k{i}"] for i in range(len(KNOBS))])


@dataclass
class Paths:
    root: Path

    @property
    def storage_url(self) -> str:
        return "sqlite:///" + (self.root / "study.db").resolve().as_posix()

    @property
    def artifacts(self) -> Path:
        return self.root / "artifacts"

    @property
    def clip(self) -> Path:
        return self.root / "main_clip.json"


class Session:
    def __init__(self, root: Path, tg_db: Path | None = None, seed: int = 5,
                 comparisons: int = MAIN_COMPARISONS, repeats: int = MAIN_REPEATS, controls: int = CONTROL_PAIRS,
                 log=print, clip_db: Path | None = None):
        self.paths = Paths(Path(root))
        self.tg_db, self.clip_db = tg_db, clip_db
        self.seed, self.target, self.repeats, self.n_controls = seed, comparisons, repeats, controls
        self.log = log
        self.paths.root.mkdir(parents=True, exist_ok=True)
        self.paths.artifacts.mkdir(parents=True, exist_ok=True)
        self.optuna, self.pref, self._register, self._report_skip, self._gp_sampler = _imports()
        self._labels = _Labels(self.paths.root / "labels.json")
        self.storage = self.optuna.storages.RDBStorage(self.paths.storage_url,
                                                       engine_kwargs={"connect_args": {"timeout": 60}})
        self.store = self.optuna.artifacts.FileSystemArtifactStore(str(self.paths.artifacts))
        self.clip: Clip | None = None
        self.view = None
        self.studies: dict[str, object] = {}
        self._fixed: dict[str, list[tuple[str, str, dict, dict]]] = {}
        self._lock = threading.Lock()
        self._announced: set[str] = set()

    # ---- setup ----
    def setup(self) -> None:
        if self.paths.clip.exists():
            self.clip = pairs.load_saved_clip(self.paths.clip)
        else:
            source = self.clip_db or self.tg_db
            if source is None:
                raise SystemExit("no saved clip and no --clip-db or --tg-db to cut one from")
            self.clip = pairs.main_clip(source)
            pairs.save_clip(self.clip, self.paths.clip)
        self.view = pairs.clip_view(self.clip)
        self.studies["controls"] = self._study("controls", fixed=True)
        self.studies["main"] = self._study("main", fixed=False)
        self._fixed["controls"] = self._control_pairs()
        study = self.studies["main"]
        if not self._st(study, "repeat_at"):
            chosen = repeat_schedule(self.target, self.repeats, self.seed)
            self._set_st(study, "repeat_at", sorted(chosen))

    def _study(self, name: str, fixed: bool):
        sampler = self.optuna.samplers.RandomSampler(seed=self.seed) if fixed else self._gp_sampler(
            seed=self.seed)
        study = self.pref.create_study(n_generate=2, storage=self.storage, sampler=sampler, study_name=name,
                                       load_if_exists=True)
        self._register(study, "artifact", artifact_key=ARTIFACT_KEY)
        return study

    def _control_pairs(self):
        if self.tg_db is None or self.n_controls <= 0:
            return []
        found = pairs.control_pairs(self.tg_db, n=self.n_controls)
        self.log(f"[controls] {len(found.pairs)} of {found.requested} requested pairs: {found.clean_pulls} of "
                 f"{found.his_pulls} pulls with him hold a clean normal-movement window, "
                 f"{found.too_wide} windows skipped as too wide for one frame"
                 + ("" if len(found.pairs) == found.requested else " (fewer pairs, nothing padded)"))
        return [(p.svg_a, p.svg_b, {"kind": "his" if p.his_side == "a" else "bot", "pull": p.pull},
                 {"kind": "bot" if p.his_side == "a" else "his", "pull": p.pull}) for p in found.pairs]

    def study_id(self, name: str) -> int:
        return self.studies[name]._study._study_id

    # ---- trial plumbing ----
    def _lab(self, study, number: int) -> dict:
        return self._labels.get(study.study_name, number)

    def _set_lab(self, study, number: int, **attrs) -> None:
        self._labels.update(study.study_name, number, **attrs)

    def _st(self, study, key: str, default=None):
        """Study-level state (the dashboard would show study attributes, so none is kept there)."""
        return self._labels.state(study.study_name).get(key, default)

    def _set_st(self, study, key: str, value) -> None:
        self._labels.update(study.study_name, "state", **{key: value})

    def _upload(self, trial, svg: str, label: str) -> None:
        path = self.paths.artifacts / f"{label}-{trial.number}.svg"
        path.write_text(svg, encoding="utf-8")
        art = self.optuna.artifacts.upload_artifact(artifact_store=self.store, file_path=str(path),
                                                    study_or_trial=trial, mimetype="image/svg+xml")
        trial.set_user_attr(ARTIFACT_KEY, art)

    def _active(self, study) -> list:
        storage, sid = study._study._storage, study._study._study_id
        from optuna.trial import TrialState
        from optuna_dashboard.preferential._system_attrs import get_preferences, get_skipped_trial_ids

        attrs = storage.get_study_system_attrs(sid)
        worse = {w for _b, w in get_preferences(attrs)}
        skipped = set(get_skipped_trial_ids(attrs))
        trials = study.get_trials(deepcopy=False, states=(TrialState.COMPLETE, TrialState.RUNNING))
        return [t for t in trials if t.number not in worse and t._trial_id not in skipped]

    def _retire(self, study, trial) -> None:
        self._report_skip(study._study._study_id, trial._trial_id, study._study._storage)
        self._set_st(study, "retired", sorted(set(self._st(study, "retired", [])) | {trial.number}))

    # ---- the generator ----
    def tick(self) -> None:
        with self._lock:
            for name in ("controls", "main", "validate"):
                if name in self.studies:
                    self._resolve_skips(self.studies[name])
            self._tick_fixed("controls")
            if "validate" in self.studies:
                self._tick_fixed("validate")
            self._tick_main()

    def _resolve_skips(self, study) -> None:
        """He skipped a card: that comparison is a can't-tell. Record it, and take the other card off the page now, so
        a challenger is never attached to a card he is about to skip (a second click would be a second, false tie)."""
        from optuna.trial import TrialState
        from optuna_dashboard.preferential._system_attrs import get_preferences, get_skipped_trial_ids

        attrs = study._study._storage.get_study_system_attrs(study._study._study_id)
        worse = {w for _b, w in get_preferences(attrs)}
        skipped = set(get_skipped_trial_ids(attrs))
        retired = set(self._st(study, "retired", []))
        live = [t for t in study.get_trials(deepcopy=False, states=(TrialState.COMPLETE, TrialState.RUNNING))
                if t.number not in worse and t.number not in retired]
        if not any(t._trial_id in skipped for t in live):
            return
        live.sort(key=lambda t: t.number)
        challenger = live[-1]
        ties = {tuple(p) for p in self._st(study, "ties", [])}
        for o in self._lab(study, challenger.number).get("vs", []):
            if o in {t.number for t in live}:
                ties.add((challenger.number, o))
        self._set_st(study, "ties", sorted(ties))
        for t in live:
            if t._trial_id not in skipped:
                self._report_skip(study._study._study_id, t._trial_id, study._study._storage)
        self._set_st(study, "retired", sorted(retired | {t.number for t in live}))

    def _tick_fixed(self, name: str) -> None:
        study = self.studies[name]
        queue = self._fixed.get(name, [])
        if not study.should_generate():
            return
        made = self._st(study, "made", 0)
        active = self._active(study)
        open_first = self._st(study, "open_first")
        if len(active) == 1 and active[0].number != open_first:
            self._retire(study, active[0])
            active = []
        if made >= len(queue):
            if name not in self._announced:
                self._announced.add(name)
                self.log(f"[{name}] finished: {len(queue)} pairs answered or on screen")
            return
        svg_a, svg_b, attrs_a, attrs_b = queue[made]
        tag = "control" if name == "controls" else "validate"
        if not active:
            trial = study.ask()
            self._upload(trial, svg_a, name)
            self._set_lab(study, trial.number, tag=tag, vs=[], **attrs_a)
            self._set_st(study, "open_first", trial.number)
        else:
            first = active[0]
            trial = study.ask()
            self._upload(trial, svg_b, name)
            self._set_lab(study, trial.number, tag=tag, vs=[first.number], **attrs_b)
            self._set_st(study, "open_first", -1)
            self._set_st(study, "made", made + 1)

    def _decided_main(self, study) -> list[analysis.Comparison]:
        trials, prefs, ties = self.read(study)
        return [c for c in analysis.comparisons(trials, prefs, ties) if c.tag in ("main", "repeat")]

    def _tick_main(self) -> None:
        study = self.studies["main"]
        if not study.should_generate():
            return
        all_trials = study.get_trials(deepcopy=False)
        active = self._active(study)
        comps_made = sum(1 for t in all_trials if self._lab(study, t.number).get("vs"))
        pending = self._st(study, "pending_repeat")
        if comps_made >= self.target and not pending:
            if "main" not in self._announced:
                self._announced.add("main")
                self.log(f"[main] {comps_made} comparisons on screen or answered: the tuning is complete once the "
                         f"last one is answered")
            return
        if pending and not any(t.number == pending["first"] for t in active):
            self._set_st(study, "pending_repeat", None)
            pending = None
        if pending and len(active) == 1 and active[0].number == pending["first"]:
            second_orig = pending["second_orig"]
            setting = self._params_of(study, second_orig)
            trial = self._enqueued(study, setting)
            self._upload(trial, pairs.render_setting(self.clip, setting, self.view)[0], "main")
            self._set_lab(study, trial.number, tag="repeat", orig=second_orig, vs=[pending["first"]])
            self._set_st(study, "pending_repeat", None)
            return
        if comps_made in self._st(study, "repeat_at", []) and not pending and len(active) <= 1:
            pick = self._pick_repeat(study)
            if pick is not None:
                for t in active:
                    self._retire(study, t)
                a, b = pick
                first, second = (a, b) if random.Random(f"{self.seed}:{comps_made}").random() < 0.5 else (b, a)
                setting = self._params_of(study, first)
                trial = self._enqueued(study, setting)
                self._upload(trial, pairs.render_setting(self.clip, setting, self.view)[0], "main")
                self._set_lab(study, trial.number, tag="repeat", orig=first, vs=[])
                self._set_st(study, "pending_repeat", {"first": trial.number, "second_orig": second})
                return
        n = len(all_trials)
        if n == 0:
            setting = DEFAULTS
        elif n == 1 and len(active) == 1:
            setting = LOW
        else:
            setting = None
        trial = self._enqueued(study, setting) if setting is not None else self._asked(study)
        s = clamp(setting_of(trial.params))
        self._upload(trial, pairs.render_setting(self.clip, s, self.view)[0], "main")
        self._set_lab(study, trial.number, tag="main", vs=[t.number for t in active])

    def _asked(self, study):
        trial = study.ask()
        for i in range(len(KNOBS)):
            trial.suggest_float(f"k{i}", 0.0, 1.0)  # opaque, unit scale: the dashboard shows no knob names or values
        return trial

    def _enqueued(self, study, setting: Setting):
        study.enqueue_trial(unit_params(setting))
        return self._asked(study)

    def _params_of(self, study, number: int) -> Setting:
        return clamp(setting_of(study.get_trials(deepcopy=False)[number].params))

    def _pick_repeat(self, study):
        """(opponent, challenger) of an earlier decided main comparison that has not come back yet."""
        comps = [c for c in self._decided_main(study) if c.tag == "main" and c.winner is not None]
        repeated = {tuple(p) for p in self._st(study, "repeated", [])}
        eligible = comps[:max(0, len(comps) - (MIN_REPEAT_GAP - 1))]
        eligible = [c for c in eligible if (c.opponent, c.challenger) not in repeated]
        if not eligible:
            return None
        c = random.Random(f"{self.seed}:{len(comps)}:pick").choice(eligible)
        self._set_st(study, "repeated", sorted(repeated | {(c.opponent, c.challenger)}))
        return c.opponent, c.challenger

    # ---- reading ----
    def read(self, study):
        from optuna_dashboard.preferential._system_attrs import get_preferences

        attrs = study._study._storage.get_study_system_attrs(study._study._study_id)
        prefs = [tuple(p) for p in get_preferences(attrs)]
        ties = {tuple(p) for p in self._st(study, "ties", [])}
        trials = [{"number": t.number, "params": dict(t.params), "attrs": self._lab(study, t.number),
                   "setting": clamp(setting_of(t.params)) if t.params else {}}
                  for t in study.get_trials(deepcopy=False)]
        return trials, prefs, ties

    def prepare_validation(self) -> str:
        """Freeze the posterior's best setting the first time and build its validation pairs against the defaults.
        Returns "validating", or "defaults_confirmed" when the best setting is the defaults (no identical pairs)."""
        from .knobs import to_unit

        main = self.studies["main"]
        if self._st(main, "validation_outcome") == "defaults_confirmed":
            return "defaults_confirmed"
        frozen = self._st(main, "validated_setting")
        if frozen is None:
            from .posterior import Posterior

            trials, prefs, _ties = self.read(main)
            params = {t["number"]: t["setting"] for t in trials if t["setting"]}
            post = Posterior(params, [p for p in prefs if p[0] in params and p[1] in params])
            best, mean_best, mean_def = post.best()
            gap = max(abs(a - b) for a, b in zip(to_unit(best), to_unit(DEFAULTS)))
            self.log(f"[validate] posterior best {gap:.2f} from the defaults on the 0-1 scale "
                     f"(mean {mean_best:.2f} against {mean_def:.2f})")
            if gap < SAME_SETTING_UNIT:
                self._set_st(main, "validation_outcome", "defaults_confirmed")
                return "defaults_confirmed"
            self._set_st(main, "validated_setting", best)
            frozen = best
        self.add_validation(clamp(frozen))
        return "validating"

    def add_validation(self, best: Setting, n: int = VALIDATE_PAIRS) -> None:
        """Fresh pairs of the posterior's best setting against the defaults (different noise seeds, sides shuffled)."""
        rng = random.Random(self.seed + 99)
        queue = []
        for i in range(n):
            seed = pairs.VARIANT_SEED + 1 + i
            svg_best, _ = pairs.render_setting(self.clip, best, self.view, seed=seed)
            svg_def, _ = pairs.render_setting(self.clip, DEFAULTS, self.view, seed=seed)
            if rng.random() < 0.5:
                queue.append((svg_best, svg_def, {"kind": "best"}, {"kind": "default"}))
            else:
                queue.append((svg_def, svg_best, {"kind": "default"}, {"kind": "best"}))
        self.studies["validate"] = self._study("validate", fixed=True)
        self._fixed["validate"] = queue

    def run(self, port: int, interval: float = 1.0) -> None:
        from optuna_dashboard import run_server

        stop = threading.Event()

        def loop():
            while not stop.is_set():
                try:
                    self.tick()
                except Exception as exc:  # keep the session alive; the cause goes to the log
                    self.log(f"[generator] {type(exc).__name__}: {exc}")
                stop.wait(interval)

        thread = threading.Thread(target=loop, daemon=True)
        thread.start()
        try:
            run_server(self.paths.storage_url, host=HOST, port=port, artifact_store=self.store)
        finally:
            stop.set()
