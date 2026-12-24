import hashlib
import json
import urllib.error

import pytest

from leeroy_picker import fetch
from leeroy_picker.corpora import Corpus
from leeroy_picker.files import Refused

TEXT = b"[10:00] <wrenling> an invented line\n"
SHA = hashlib.sha256(TEXT).hexdigest()


@pytest.fixture
def corpus(fake_http):
    fake_http.files["/r1/data/a.txt"] = TEXT

    def make(sha256=SHA, **over):
        return Corpus(**{"name": "invented", "enabled": True, "licence": "MIT", "checked": "2026-12-24",
                         "revision": "r1", "format": "irc", "download": fake_http.url + "/{revision}/{file}",
                         "files": {"data/a.txt": sha256}, **over})
    return make


def test_fetch_refuses_a_hash_mismatch(tmp_path, corpus):
    with pytest.raises(Refused):
        fetch.fetch(corpus(sha256="0" * 64), tmp_path)
    assert not [p for p in tmp_path.rglob("*") if p.is_file()]


def test_fetch_puts_a_revision_in_its_own_folder_once(tmp_path, corpus, fake_http):
    assert fetch.fetch(corpus(), tmp_path) == ["data/a.txt"]
    there = tmp_path / "invented" / "r1" / "data" / "a.txt"
    assert there.read_bytes() == TEXT
    fetch.fetch(corpus(), tmp_path)
    assert fake_http.asked == ["/r1/data/a.txt"]
    there.write_bytes(b"changed")
    fetch.fetch(corpus(), tmp_path)
    assert there.read_bytes() == TEXT and len(fake_http.asked) == 2


def test_a_wrong_file_that_was_there_goes_even_when_no_right_one_comes(tmp_path, corpus, fake_http):
    there = tmp_path / "invented" / "r1" / "data" / "a.txt"
    there.parent.mkdir(parents=True)
    there.write_bytes(b"changed")
    fake_http.files["/r1/data/a.txt"] = b"changed too"
    with pytest.raises(Refused):
        fetch.fetch(corpus(), tmp_path)
    assert not there.exists()
    there.write_bytes(b"changed")
    fake_http.files.clear()
    with pytest.raises(urllib.error.HTTPError):
        fetch.fetch(corpus(), tmp_path)
    assert not there.exists()


def test_nothing_is_fetched_into_a_git_checkout(tmp_path, corpus, fake_http):
    (tmp_path / ".git").mkdir()
    for get in (lambda: fetch.fetch(corpus(), tmp_path / "corpora"), lambda: fetch.fetch_model(tmp_path / "models")):
        with pytest.raises(Refused, match="output_in_git_checkout"):
            get()
    assert fake_http.asked == [] and [p.name for p in tmp_path.iterdir()] == [".git"]
    fetch.fetch(corpus(), tmp_path / "picker-data" / "corpora")


def test_fetch_refuses_a_disabled_corpus(tmp_path, corpus, fake_http):
    with pytest.raises(Refused):
        fetch.fetch(corpus(enabled=False), tmp_path)
    assert fake_http.asked == []


def test_checked_folder_refuses_a_missing_or_changed_file(tmp_path, corpus):
    with pytest.raises(Refused):
        fetch.checked_folder(corpus(), tmp_path)
    fetch.fetch(corpus(), tmp_path)
    assert fetch.checked_folder(corpus(), tmp_path) == tmp_path / "invented" / "r1"
    (tmp_path / "invented" / "r1" / "data" / "a.txt").write_bytes(b"changed")
    with pytest.raises(Refused):
        fetch.checked_folder(corpus(), tmp_path)


def test_fetch_model_checks_large_files_by_sha256_and_small_ones_by_git_blob(tmp_path, fake_http, monkeypatch):
    blob = hashlib.sha1(b"blob %d\0" % len(TEXT) + TEXT).hexdigest()
    monkeypatch.setattr(fetch, "MODEL_URL", fake_http.url + "/{revision}/{file}")
    monkeypatch.setattr(fetch, "MODEL_FILES", {"weights.bin": SHA, "config.json": blob})
    for name in ("weights.bin", "config.json"):
        fake_http.files[f"/{fetch.MODEL_REVISION}/{name}"] = TEXT
    folder = fetch.fetch_model(tmp_path)
    assert folder == tmp_path / "deberta-v3-base" / fetch.MODEL_REVISION
    assert sorted(p.name for p in folder.iterdir()) == ["config.json", "weights.bin"]
    manifest = folder.with_name(folder.name + ".json")      # beside the folder: nothing else may be in it
    assert json.loads(manifest.read_bytes()) == {
        "model": "deberta-v3-base", "revision": fetch.MODEL_REVISION, "files": {"config.json": SHA, "weights.bin": SHA}}
    was = manifest.read_bytes()
    fetch.fetch_model(tmp_path)
    assert manifest.read_bytes() == was and fetch.checked_model(tmp_path) == folder
    monkeypatch.setattr(fetch, "MODEL_FILES", {"config.json": "0" * 40})
    with pytest.raises(Refused):
        fetch.fetch_model(tmp_path / "again")


def test_checked_model_refuses_a_missing_a_changed_and_an_unpinned_file(tmp_path, monkeypatch):
    monkeypatch.setattr(fetch, "MODEL_FILES", {"weights.bin": SHA, "config.json": SHA})
    folder = tmp_path / "deberta-v3-base" / fetch.MODEL_REVISION
    folder.mkdir(parents=True)
    (folder / "weights.bin").write_bytes(TEXT)
    with pytest.raises(Refused, match="model_not_fetched"):
        fetch.checked_model(tmp_path)
    (folder / "config.json").write_bytes(TEXT)
    assert fetch.checked_model(tmp_path) == folder
    (folder / "config.json").write_bytes(b"changed")
    with pytest.raises(Refused, match="model_not_fetched"):
        fetch.checked_model(tmp_path)
    (folder / "config.json").write_bytes(TEXT)
    (folder / "model.safetensors").write_bytes(b"what a loader would take first")
    with pytest.raises(Refused, match="model_with_other_files"):
        fetch.checked_model(tmp_path)


def test_the_model_is_pinned():
    assert len(fetch.MODEL_REVISION) == 40 and "{revision}" in fetch.MODEL_URL
    assert len(fetch.MODEL_FILES["pytorch_model.bin"]) == len(fetch.MODEL_FILES["spm.model"]) == 64
