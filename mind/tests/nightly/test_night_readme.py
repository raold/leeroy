"""nightly/README.md lists the night's stages as the code runs them."""
import re
from importlib import resources

from leeroy_mind.nightly.pipeline import STAGES


def test_the_readme_lists_every_stage_in_order_with_its_model():
    text = resources.files("leeroy_mind.nightly").joinpath("README.md").read_text("utf-8")
    rows = re.findall(r"^\| `(\w+)` \| ([\w-]+) \|", text, re.M)
    assert rows == [(s.name, s.model or "none") for s in STAGES]
