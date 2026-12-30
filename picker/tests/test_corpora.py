import json

import pytest

from leeroy_picker.corpora import ALLOWED_LICENCES, load_registry
from leeroy_picker.files import Refused

GOOD = {"licence": "CC-BY-4.0", "checked": "2026-12-24", "revision": "0" * 40, "format": "irc",
        "download": "https://example.invalid/{revision}/{file}", "files": {"data/a.txt": "0" * 64}}


def write_registry(tmp_path, *, enabled, **over):
    entry = {**GOOD, "enabled": enabled, **over}
    files = entry.pop("files")
    lines = ["[invented]", *(f"{k} = {json.dumps(v)}" for k, v in entry.items()), "[invented.files]",
             *(f"{json.dumps(k)} = {json.dumps(v)}" for k, v in files.items())]
    path = tmp_path / "corpora.toml"
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


def test_registry_refuses_unconfirmed_or_non_permissive_licences(tmp_path):
    assert load_registry(write_registry(tmp_path, enabled=True))[0].enabled
    for bad in (dict(checked=""), dict(licence="CC-BY-NC-4.0"), dict(licence="")):
        with pytest.raises(Refused):
            load_registry(write_registry(tmp_path, enabled=True, **bad))


@pytest.mark.parametrize("bad", [
    dict(revision=""), dict(files={}), dict(files={"a.txt": "0" * 40}), dict(files={"../a.txt": "0" * 64}),
    dict(files={"/a.txt": "0" * 64}), dict(files={"c:/a.txt": "0" * 64}), dict(format="unknown"),
    dict(download="http://example.invalid/{file}"), dict(checked="soon"), dict(licnce="MIT")])
def test_registry_refuses_an_enabled_corpus_that_is_not_pinned_or_readable(tmp_path, bad):
    with pytest.raises(Refused):
        load_registry(write_registry(tmp_path, enabled=True, **bad))


def test_a_disabled_corpus_says_why(tmp_path):
    off = dict(enabled=False, licence="", checked="", files={})
    assert load_registry(write_registry(tmp_path, reason="no licence on its page", **off))[0].enabled is False
    with pytest.raises(Refused):
        load_registry(write_registry(tmp_path, **off))


def test_the_shipped_registry():
    corpora = {c.name: c for c in load_registry()}
    assert set(corpora) == {"irc_disentanglement", "twitchchat", "conda"}
    irc = corpora["irc_disentanglement"]
    assert irc.enabled and irc.licence in ALLOWED_LICENCES and irc.contexts == 10000 and len(irc.revision) == 40
    sessions = {f.removesuffix(".ascii.txt") for f in irc.files if f.endswith(".ascii.txt")}
    assert len(irc.files) == 2 * len(sessions) == 346
    assert all(f"{s}.annotation.txt" in irc.files for s in sessions)
    assert corpora["twitchchat"].share_max == 0.20
    assert [c.name for c in corpora.values() if c.enabled] == ["irc_disentanglement"]
