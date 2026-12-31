"""Downloads, and nothing else in this package does: the enabled corpora and the base model, each at a
pinned revision in a folder of its own, every file checked before it gets its name."""
import hashlib
import json
import os
import shutil
import urllib.request
from pathlib import Path

from .corpora import Corpus
from .files import Refused, check_out, sha256

CORPORA = Path("F:/leeroy-train/corpora")
MODELS = Path("F:/leeroy-train/models")
TIMEOUT_S = 60

# DeBERTa-v3-base, MIT (huggingface.co/microsoft/deberta-v3-base, read 2026-12-24). The repository
# lists a sha256 for its large files and a git blob id for the small ones; each is pinned by what it has.
MODEL_URL = "https://huggingface.co/microsoft/deberta-v3-base/resolve/{revision}/{file}"
MODEL_REVISION = "8ccc9b6f36199bec6961081d44eb72fb3f7353f3"
MODEL_FILES = {
    "config.json": "904b7ba900060d5ff61289fb29bee393189716c7",
    "pytorch_model.bin": "691d48a2800b926a19e3051def466fc2cca4f59a15e42ce4a0cf7f1b380b5e33",
    "spm.model": "c679fbf93643d19aab7ee10c0b99e460bdbc02fedf34b92b05af343b4af586fd",
    "tokenizer_config.json": "acfd94e399c5659e4bed75f91b4ee24b111fc7a6",  # gitleaks:allow
}


def matches(path: Path, pin: str) -> bool:
    """Whether the file is the pinned one: by its sha256, or by its git blob id for a pin of 40."""
    if len(pin) == 64:
        return sha256(path) == pin
    raw = path.read_bytes()
    return hashlib.sha1(b"blob %d\0" % len(raw) + raw, usedforsecurity=False).hexdigest() == pin


def _get(folder: Path, url: str, revision: str, files) -> None:
    check_out(folder)
    for name, pin in files.items():
        path = folder / name
        if path.is_file():
            if matches(path, pin):
                continue
            path.unlink()       # now: the download may fail
        path.parent.mkdir(parents=True, exist_ok=True)
        part = path.with_name(path.name + ".part")
        try:
            with urllib.request.urlopen(url.format(revision=revision, file=name), timeout=TIMEOUT_S) as reply, \
                    open(part, "wb") as f:
                shutil.copyfileobj(reply, f)
            if not matches(part, pin):
                raise Refused("not_the_pinned_file", name)
            os.replace(part, path)
        finally:
            part.unlink(missing_ok=True)


def _all_there(folder: Path, files) -> bool:
    return all((folder / name).is_file() and matches(folder / name, pin) for name, pin in files.items())


def _folder(corpus: Corpus, dest_root: Path) -> Path:
    if not corpus.enabled:
        raise Refused("corpus_off", corpus.name)
    return Path(dest_root) / corpus.name / corpus.revision


def fetch(corpus: Corpus, dest_root: Path = CORPORA) -> list[str]:
    """The corpus's files into <dest_root>/<name>/<revision>/, but for those already there; their paths
    in it."""
    _get(_folder(corpus, dest_root), corpus.download, corpus.revision, corpus.files)
    return list(corpus.files)


def checked_folder(corpus: Corpus, dest_root: Path = CORPORA) -> Path:
    """Where `fetch` put the corpus; refused unless every file is there and the pinned one."""
    folder = _folder(corpus, dest_root)
    if not _all_there(folder, corpus.files):
        raise Refused("corpus_not_fetched", corpus.name)
    return folder


def _model_folder(dest_root: Path) -> Path:
    return Path(dest_root) / "deberta-v3-base" / MODEL_REVISION


def fetch_model(dest_root: Path = MODELS) -> Path:
    """The base model into <dest_root>/deberta-v3-base/<revision>/, which it returns, and what that holds into
    <revision>.json beside it: the one file by which a GPU run's plan names the model."""
    folder = _model_folder(dest_root)
    _get(folder, MODEL_URL, MODEL_REVISION, MODEL_FILES)
    raw = json.dumps({"model": folder.parent.name, "revision": MODEL_REVISION,
                      "files": {name: sha256(folder / name) for name in sorted(MODEL_FILES)}}, indent=1).encode() + b"\n"
    manifest = folder.with_name(folder.name + ".json")
    if not manifest.is_file() or manifest.read_bytes() != raw:
        manifest.write_bytes(raw)
    return folder


def checked_model(dest_root: Path = MODELS) -> Path:
    """Where `fetch_model` put the model, for whoever loads it; refused unless every file is there and the
    pinned one, and no other: a loader would take a model.safetensors before the pinned weights."""
    folder = _model_folder(dest_root)
    if not _all_there(folder, MODEL_FILES):
        raise Refused("model_not_fetched")
    if {p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file()} != set(MODEL_FILES):
        raise Refused("model_with_other_files")
    return folder
