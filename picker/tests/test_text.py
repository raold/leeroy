import json
from pathlib import Path

import pytest

from leeroy_picker.text import channel_tag, mask_public, normalize

HERE = Path(__file__).resolve().parent
GOLDEN_FILE = HERE / "fixtures" / "text_golden.json"
MINDS = HERE.parents[1] / "mind" / "tests" / "fixtures" / "picker_text_golden.json"
GOLDEN = json.loads(GOLDEN_FILE.read_text(encoding="utf-8"))


def test_normalize_matches_the_shared_golden():
    assert [normalize(c["in"]) for c in GOLDEN["normalize"]] == [c["out"] for c in GOLDEN["normalize"]]


def test_channel_tag_matches_the_shared_golden():
    assert [channel_tag(c["in"]) for c in GOLDEN["channel_tag"]] == [c["out"] for c in GOLDEN["channel_tag"]]


@pytest.mark.skipif(not MINDS.exists(), reason="the mind is not in this tree")
def test_the_golden_is_the_minds_byte_for_byte():
    assert GOLDEN_FILE.read_bytes() == MINDS.read_bytes()


@pytest.mark.parametrize("text, masked", [
    ("bob_: try it again", "[NAME] try it again"),
    ("BOB_, try it", "[NAME], try it"),
    ("i told Bob_ twice, bob_'s fine", "i told [NAME] twice, [NAME]'s fine"),
    ("ask [zed]^ or -zed2-", "ask [NAME] or -[NAME]-"),
    ("bob_by and bobsled stay", "bob_by and bobsled stay"),
    ("note: nobody here", "note: nobody here"),
    ("[NAME] stays [NAME]", "[NAME] stays [NAME]"),
])
def test_mask_public_masks_nicks_and_the_prefix_of_an_answer(text, masked):
    assert mask_public(text, ["bob_", "[Zed]^", "zed2"]) == masked
