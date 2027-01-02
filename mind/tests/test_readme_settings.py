"""The settings tables in the READMEs name real settings, and say rightly which are on by default."""
from dataclasses import fields
from pathlib import Path
import re

import pytest

import leeroy_mind
from leeroy_mind.config import TalkCfg
from leeroy_mind.guards.config import GuardsCfg
from leeroy_mind.guild.config import DkpConfig, GuildConfig
from leeroy_mind.learn.config import LearnCfg
from leeroy_mind.photos.config import PhotosConfig
from leeroy_mind.server.config import ServerConfig
from leeroy_mind.training.config import TrainingConfig
from leeroy_mind.world.config import WorldCfg

PACKAGE = Path(leeroy_mind.__file__).parent
# README -> its config classes, and the words before its table that say "on by default" for every switch in it
TABLES = {"learn": ((LearnCfg,), True), "guards": ((GuardsCfg,), True),
          "training": ((TrainingConfig,), True), "world": ((WorldCfg,), True),
          "talk": ((TalkCfg,), True), "server": ((ServerConfig,), True), "photos": ((PhotosConfig,), True),
          "guild": ((GuildConfig, DkpConfig), False)}


@pytest.mark.parametrize("package", TABLES)
def test_settings_table_matches_the_config(package):
    classes, says_on = TABLES[package]
    defaults = {f.name: f.default for c in classes for f in fields(c)}
    text = (PACKAGE / package / "README.md").read_text(encoding="utf-8")
    table = text.split("| Key | What it does |", 1)[1].split("\n\n", 1)[0]
    rows = [line.split("|")[1:3] for line in table.splitlines()[2:]]
    assert len(rows) >= 3
    for keys, does in rows:
        for key in re.findall(r"`(?:\[[\w.]+\] )?(\w+)`", keys):
            assert key in defaults, key
            if says_on and isinstance(defaults[key], bool):
                assert defaults[key] is ("off by default" not in does), key
