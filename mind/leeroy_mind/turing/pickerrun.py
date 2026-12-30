"""The picker's GPU run: `prepare` writes its plan and what its phases read, and starts nothing.

    bench            three drafts against one on the live model (bar B1)
    public-replies   the live model's replies to the public contexts; left out when they are there
    train            merges the pairs, trains
    export           ONNX, and the scores of everything held out
    gate             the baseline's scores, then gate P0 (`turing picker gate --run`)

All but the last are commands of picker/, in its own venv. Everything a run makes goes into
<repo>/picker-data/models/<run id>/. The lines the judges read come from mind.db, so `prepare` writes them
there too, masked: both pickers are scored on the same ones, however long the plan waits for its go. It also
copies the public contexts and the replies that are there, which another run's go may add to."""
import asyncio
import json
import os
import re
import subprocess
import time
import tomllib
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from leeroy_mind.gputrain import ledger, plan as gpuplan
from leeroy_mind.gputrain.plan import LIVE_MODEL, Input, Phase, Plan
from leeroy_mind.lifecycle import venv_python
from leeroy_mind.llm.client import LLMError
from leeroy_mind.nightly.gpu import HttpOllamaAdmin
from leeroy_mind.talk import pickclient

from . import pickergate
from .pickergate import Refused
from .pickerpanel import Reader, Said
from .pickertext import context_hash

TRAIN_ROOT = Path("F:/leeroy-train")    # where picker/ keeps its corpora, replies and base model
PROMPTS_MIN = 100       # what picker/'s bench takes at least (leeroy_picker/bench.py)
REPLIES_MIN = 0.95      # of the contexts: a reply that failed is not worth another half hour
TORCH_BUILD = "cu128"   # the index picker/README.md names; torch from PyPI has no CUDA on Windows
ANSWER_S = 300.0        # what a question to picker/'s Python may take
CHECKS = ("B1 three drafts cost at most 1 s more at p50 and, with the wait capped, 1.5 s more at p90",
          *(f"P0 {name}" for name in (*pickergate.BLOCKING, "flags_auc", "baseline_margin")))


# -- the judges' lines -----------------------------------------------------------------------------------

@dataclass(frozen=True)
class Judged:
    """The judges' lines said after a dataset's cut: `pairs` as (the row's head, his line, the other), `blind`
    as (id, whether it is his, the line)."""
    pairs: list[tuple[dict, Said, Said]]
    blind: list[tuple[str, bool, Said]]
    skipped: int = 0        # malformed blind sets

    @property
    def kinds(self) -> Counter:
        return Counter(head["kind"] for head, _, _ in self.pairs)


def read_judged(reader: Reader) -> Judged:
    marked, skipped = reader.blind_set()
    return Judged([({"id": f"j1:{c.id}", "source": "j1", "kind": c.kind}, c.his, c.other) for c in reader.controls()],
                  [(f"j2:{ident}", his, said) for ident, his, said in marked or ()], skipped)


def _judged_rows(judged: Judged) -> list[dict]:
    side = lambda s: {"context": list(s.context), "channel": s.channel, "text": s.text}
    return ([{**head, "human": side(his), "bot": side(other)} for head, his, other in judged.pairs]
            + [{"id": ident, "source": "j2", "human" if his else "bot": side(said)}
               for ident, his, said in judged.blind])


def load_judged(path: Path) -> Judged:
    side = lambda d: Said(tuple(d["context"]), d["channel"], d["text"])
    with pickergate.reading("the judged lines' file"):
        rows = pickergate.read_jsonl(path)
        return Judged([({k: r[k] for k in ("id", "source", "kind")}, side(r["human"]), side(r["bot"]))
                       for r in rows if r["source"] == "j1"],
                      [(r["id"], "human" in r, side(r["human"] if "human" in r else r["bot"]))
                       for r in rows if r["source"] == "j2"])


# -- picker/'s own Python --------------------------------------------------------------------------------

_INSTALLED = """import json, sys
from importlib import metadata
def version(name):
    try:
        return metadata.version(name)
    except metadata.PackageNotFoundError:
        return None
print(json.dumps({name: version(name) for name in sys.argv[1:]}))"""


def _ask(python: Path, *args, cwd: Path | None = None) -> str:
    """What `python` prints for `args`, whatever it ends with."""
    try:
        return subprocess.run([str(python), *map(str, args)], stdin=subprocess.DEVNULL, capture_output=True,
                              encoding="utf-8", errors="replace", timeout=ANSWER_S, cwd=cwd).stdout
    except (OSError, subprocess.SubprocessError):
        raise Refused("the Python of picker/'s venv does not run: see its README") from None


def _versions(python: Path, names: Sequence[str]) -> dict[str, str | None]:
    """What is installed there, None for a package that is not. Nothing is imported."""
    said = _ask(python, "-I", "-c", _INSTALLED, *names)
    with pickergate.reading("the answer of picker/'s Python"):
        got = json.loads(said)
        return {name: got[name] for name in names}


def _pins(picker: Path) -> dict[str, str]:
    """The packages a run needs, with their versions: picker/'s `train` extra."""
    with pickergate.reading("picker/pyproject.toml"):
        extra = tomllib.loads((picker / "pyproject.toml").read_text(encoding="utf-8"))
        return dict(pin.split("==") for pin in extra["project"]["optional-dependencies"]["train"])


def _can_train(python: Path, picker: Path) -> None:
    """Refused, with their names, when packages are missing or not the pinned ones: the run would find out
    after the bench and the replies."""
    pins, wrong = _pins(picker), []
    for name, got in _versions(python, list(pins)).items():
        version, _, build = (got or "").partition("+")
        if got is None:
            wrong.append(f"{name} is missing")
        elif version != pins[name]:
            wrong.append(f"{name} is {got}, not {pins[name]}")
        elif name == "torch" and build != TORCH_BUILD:
            wrong.append(f"torch is {got}, not its {TORCH_BUILD} build")
    if wrong:
        raise Refused(f"picker/'s venv cannot train: {', '.join(wrong)}. Its README has the command")


def _check(python: Path, picker: Path, refused: str, *command) -> None:
    """Refused, as `refused` and the code, when this check of picker/'s ends with one: it alone knows its card
    and which replies no pair takes."""
    said = _ask(python, "-m", "leeroy_picker", *command, cwd=picker)
    with pickergate.reading("the answer of picker/'s Python"):
        last = json.loads(said.splitlines()[-1])
        if last["type"] != "done":
            raise Refused(f"{refused}: {last['code']}")


# -- the plan --------------------------------------------------------------------------------------------

def _live_digest(url: str, model: str) -> str:
    """The digest of the live model's weights: it names the folder of its replies."""
    try:
        digest = asyncio.run(HttpOllamaAdmin(url).digest(model))
    except LLMError:
        raise Refused("Ollama does not answer: its digest of the live model names the replies' folder") from None
    if digest is None:
        raise Refused("Ollama does not have the live model")
    return digest


def _rows(raw: bytes) -> list[dict]:
    return [json.loads(line) for line in raw.split(b"\n") if line]


def _contexts(path: Path) -> tuple[bytes, set[tuple[str, str]]]:
    """The public contexts' file, and each by its id and lines. Refused when too few are of people held out
    for the gate: `train` refuses that too, after the bench and the replies."""
    with pickergate.reading("the public contexts' file"):
        raw = path.read_bytes()
        rows = _rows(raw)
        held, asked = sum(r["split"] == "holdout_speakers" for r in rows), {
            (r["id"], context_hash(r["lines"])) for r in rows}
    if held < pickergate.PUBLIC_MIN:
        raise Refused(f"only {held} public contexts are of people held out, and the gate takes no fewer than "
                      f"{pickergate.PUBLIC_MIN}: sample more")
    return raw, asked


def _replied(replies: Path, asked: set[tuple[str, str]]) -> bytes | None:
    """The live model's replies, when they are there for these contexts."""
    try:
        raw = replies.read_bytes()
        there = {(r["id"], r["context"]) for r in _rows(raw)}
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return raw if len(asked & there) >= REPLIES_MIN * len(asked) > 0 else None


def _put(path: Path, raw: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".new")
    tmp.write_bytes(raw)
    os.replace(tmp, path)


@dataclass(frozen=True)
class Prepared:
    path: Path
    plan: Plan
    judged: Judged


def prepare(data: pickergate.Dataset, run: str, *, data_dir: Path, out: Path, live: str, ollama: str, judged: Judged,
            train_root: Path = TRAIN_ROOT, seed: str = "picker") -> Prepared:
    """Writes the plan `run` over `data` and the judges' lines into `out`, the run's new folder. Refused when
    something its phases need is missing, or when the run has begun."""
    repo, plan_file = Path(data_dir).parent, Path(data_dir) / ledger.PLANS / f"{run}.toml"
    if not re.fullmatch(gpuplan.ID_RE, run):
        raise Refused("--run takes an id like picker-1")
    active = ledger.read_active(data_dir)
    if active is not None and active.get("id") == run:
        raise Refused(f"{run} is under way")
    if (out / "train.jsonl").exists():
        raise Refused(f"{run} has begun: give its plan another go, or take a new id")
    picker = pickclient.python(repo)
    if not picker.is_file():
        raise Refused("picker/ has no venv yet: see its README")
    _can_train(picker, repo / "picker")
    preset = data.path / "preset.json"
    with pickergate.reading("the dataset's preset.json"):
        if json.loads(preset.read_text(encoding="utf-8"))["model"] != live:
            raise Refused("the dataset was exported with another live model: export a new one")
    with pickergate.reading("the dataset's bench_prompts.jsonl"):
        prompts = len(_rows((data.path / "bench_prompts.jsonl").read_bytes()))
    if prompts < PROMPTS_MIN:
        raise Refused(f"the dataset has {prompts} prompts for the bench, which takes no fewer than {PROMPTS_MIN}: "
                      "export a new one when the guild has talked more")
    contexts = Path(train_root) / "picker" / "contexts.jsonl"
    if not contexts.is_file():
        raise Refused(f"no public contexts: `leeroy_picker public sample --out {contexts}` first")
    models = Path(train_root) / "models"
    base = sorted((models / "deberta-v3-base").glob("*.json"))
    if len(base) != 1:
        raise Refused("no base model, or more than one: `leeroy_picker fetch --model` first")
    all_replies, digest = Path(train_root) / "picker" / "replies", _live_digest(ollama, live)
    replies = all_replies / digest / "replies.jsonl"
    of_contexts, asked = _contexts(contexts)
    # complete or not: `train` would learn from old ones, and `public-replies` adds none to them
    _check(picker, repo / "picker", f"no run can use the replies in {replies.parent}, see picker/README.md",
           "public", "check", "--replies", replies.parent, "--preset", preset)
    of_replies = _replied(replies, asked)
    if of_replies is not None:
        _check(picker, repo / "picker", "`train` would refuse the pairs and the replies that are there",
               "pairs", "check", "--local", data.path / "pairs_local.jsonl", "--public-replies", replies,
               "--contexts", contexts, "--seed", seed)
    # the run's own, as those are everybody's: another run's go adds to the replies
    contexts = out / "contexts.jsonl"
    if of_replies is not None:
        replies = out / "replies.jsonl"

    def phase(name: str, gpu: str, minutes: float, gib: float, *args, **more) -> Phase:
        return Phase(name, gpu, float(minutes), float(gib), (str(picker), "-m", "leeroy_picker", *map(str, args)),
                     cwd=str(repo / "picker"), **more)
    d, on_live = data.path, f"ollama:{LIVE_MODEL}"
    phases = [
        phase("bench", on_live, 10, 19, "bench", "--prompts", d / "bench_prompts.jsonl", "--preset", preset,
              "--out", out / "bench.json", "--ollama", ollama),
        phase("public-replies", on_live, 30, 19, "public", "generate", "--contexts", contexts, "--preset", preset,
              "--out", all_replies, "--digest", digest, "--ollama", ollama),
        phase("train", "free", 25, 6, "train", "--local", d / "pairs_local.jsonl", "--public-replies", replies,
              "--contexts", contexts, "--seed", seed, "--models", models, "--out", out, checkpoint_every_min=10.0),
        phase("export", "none", 10, 0, "finish", "--run", out, "--manifest", d / "manifest.json", "--judged",
              out / "judged.jsonl"),
        Phase("gate", "none", 5.0, 0.0, (str(venv_python(repo)), "-m", "leeroy_mind", "turing", "picker", "gate",
                                         "--dataset", str(d), "--run", str(out), "--seed", seed,
                                         "--data-dir", str(data_dir)),
              cwd=str(repo / "mind"))]
    _put(out / "judged.jsonl", "".join(
        json.dumps(r, ensure_ascii=False) + "\n" for r in _judged_rows(judged)).encode("utf-8"))
    _put(contexts, of_contexts)
    if of_replies is None:
        (out / "replies.jsonl").unlink(missing_ok=True)     # of an earlier `prepare`
    else:
        _put(replies, of_replies)
    inputs = [d / "manifest.json", contexts, base[0], out / "judged.jsonl"] + [replies] * (of_replies is not None)
    plan = Plan(id=run, track="picker", purpose=f"train the reply picker on dataset {data.version}, then gate P0",
                prepared=time.time(), inputs=tuple(Input(str(p), pickclient.digest(p)) for p in inputs),
                phases=tuple(p for p in phases if of_replies is None or p.name != "public-replies"),
                disk_gib=15.0, ram_gib=16.0, checks=CHECKS)
    gpuplan.validate(plan)
    _put(plan_file, gpuplan.dump(plan).encode("utf-8"))
    return Prepared(plan_file, gpuplan.load(plan_file), judged)
