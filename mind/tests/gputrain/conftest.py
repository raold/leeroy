from dataclasses import replace
from pathlib import Path

import pytest

from dbtemplate import open_migrated
from leeroy_mind.gputrain.plan import Input, Phase, Plan, dump

PY = "F:/azerothcore/picker/.venv/Scripts/python.exe"


def phase(name, gpu, est_min, vram_gib, **kw) -> Phase:
    return Phase(name, gpu, est_min, vram_gib, (PY, "-m", "leeroy_picker", name), **kw)


PICKER_1 = Plan(
    id="picker-1", track="picker", purpose="train the scorer that picks the most human of 3 drafts",
    prepared=1_800_000_000.0, inputs=(Input("picker-data/pairs.jsonl", "cd" * 32),),
    phases=(phase("bench", "ollama:<live>", 10.0, 19.0), phase("public-replies", "ollama:<live>", 30.0, 19.0),
            phase("train", "free", 25.0, 6.0), phase("export", "none", 10.0, 0.0),
            phase("gate", "none", 5.0, 0.0)),
    disk_gib=10.0, ram_gib=16.0, checks=("auc above 0.75", "no explicit-share regression"))


def replace_plan(plan: Plan, edit: dict) -> Plan:
    return replace(plan, **edit)


def phase_edit(index: int, **kw) -> dict:
    phases = list(PICKER_1.phases)
    phases[index] = replace(phases[index], **kw)
    return dict(phases=tuple(phases))


def modes(*gpus: str) -> dict:
    return dict(phases=tuple(replace(p, gpu=g) for p, g in zip(PICKER_1.phases, gpus, strict=False)))


def write_plan(tmp: Path, plan: Plan) -> Path:
    path = tmp / "gputrain" / "plans" / f"{plan.id}.toml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(dump(plan), encoding="utf-8")
    return path


@pytest.fixture
def migrated_db(tmp_path):
    conn = open_migrated(tmp_path / "mind.db")
    conn.row_factory = None
    yield conn
    conn.close()
