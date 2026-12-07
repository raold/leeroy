import hashlib
from datetime import datetime, timezone

import pytest

from leeroy_mind.gputrain.plan import (Check, PlanError, Phase, digest, dump, load, preview,
                                       quiet_min)

from .conftest import PICKER_1, modes, phase_edit, replace_plan, write_plan


def LOCAL(ts):
    return datetime.fromtimestamp(ts, timezone.utc)


def test_plan_round_trips_and_digest_is_the_file_hash(tmp_path):
    p = write_plan(tmp_path, PICKER_1)
    assert load(p) == PICKER_1 and digest(p) == hashlib.sha256(p.read_bytes()).hexdigest()


def test_dump_is_deterministic_and_awkward_text_survives(tmp_path):
    plan = replace_plan(PICKER_1, dict(purpose='say "hi"\\ é \x7f', checks=("a\nb",)))
    assert dump(plan) == dump(plan)
    assert load(write_plan(tmp_path, plan)) == plan


def test_quiet_minutes_sum_gpu_phases_plus_the_last_modes_restore():
    assert quiet_min(PICKER_1) == 10 + 30 + 25 + 0.5


def test_quiet_minutes_use_the_exclusive_restore_and_zero_without_gpu():
    plan = replace_plan(PICKER_1, modes("none", "exclusive", "none"))
    assert quiet_min(plan) == 30 + 1.0
    assert quiet_min(replace_plan(PICKER_1, modes("none", "none"))) == 0.0


@pytest.mark.parametrize("edit, code", [
    (dict(id="Picker 1"), "bad_id"), (dict(track="voice"), "bad_track"), (dict(phases=()), "no_phases"),
    (phase_edit(2, gpu="free", vram_gib=12.0), "needs_exclusive"), (phase_edit(0, gpu="ollama:"), "bad_gpu"),
    (phase_edit(0, gpu="ollama:a,"), "bad_gpu"), (phase_edit(0, gpu="gpu"), "bad_gpu"),
    (modes("exclusive", "none", "free"), "cpu_between_gpu"), (dict(checks=()), "no_checks"),
    (phase_edit(3, cmd=("python", "-m", "x")), "bad_cmd"), (phase_edit(3, cmd=()), "bad_cmd"),
    (phase_edit(3, est_min=0.0), "bad_number"), (phase_edit(2, vram_gib=-1.0), "bad_number"),
    (dict(disk_gib=-1.0), "bad_number"), (dict(ram_gib=float("nan")), "bad_number"),
    (dict(phases=PICKER_1.phases * 3), "no_phases")])
def test_invalid_plans_are_refused_with_a_code(tmp_path, edit, code):
    with pytest.raises(PlanError) as e:
        load(write_plan(tmp_path, replace_plan(PICKER_1, edit)))
    assert e.value.code == code


def test_unreadable_or_malformed_files_are_refused(tmp_path):
    bad = tmp_path / "x.toml"
    bad.write_text("id = ", encoding="utf-8")
    with pytest.raises(PlanError) as e:
        load(bad)
    assert e.value.code == "bad_plan"
    bad.write_text('id = "picker-1"\n', encoding="utf-8")
    with pytest.raises(PlanError):
        load(bad)


def test_leading_and_trailing_cpu_phases_are_allowed(tmp_path):
    assert load(write_plan(tmp_path, replace_plan(PICKER_1, modes("none", "exclusive", "none"))))


def test_phase_modes_and_models():
    two = Phase("p", "ollama:a,b", 1.0, 1.0, ("/x",))
    assert (two.mode, two.models, two.quiet) == ("ollama", ("a", "b"), True)
    assert Phase("p", "none", 1.0, 0.0, ("/x",)).quiet is False


def test_preview_shows_phases_quiet_time_and_the_fixed_closing_lines():
    text = preview(PICKER_1, [Check("offline in WoW", True), Check("no other GPU program", True),
                              Check("F: 1.7 TB free", True)],
                   ["tonight's night run (paused 66 min)", "no offline raid due"], local=LOCAL)
    lines = text.splitlines()
    assert lines[0].startswith("GPU run picker-1 (Track 1, humanness picker)")
    assert lines[0].endswith("prepared 01-15 08:00")
    assert "GPU free, no chat model" in text and "CPU only, guild back" in text
    assert "live model on Ollama" in text
    assert "Guild quiet: about 66 min (everyone stays online; nobody speaks in WoW or Discord)" in lines
    assert "Waits meanwhile: tonight's night run (paused 66 min); no offline raid due" in lines
    assert "Checks now: offline in WoW ok | no other GPU program ok | F: 1.7 TB free ok" in lines
    assert lines[-3:] == [
        "If you log in or post on Discord: the run stops, the guild is back in about 15-30 s",
        "If another program starts using the GPU: the run stops and the GPU stays free for it",
        "[ Go ]  [ Not now ]"]
    assert lines[-1] == "[ Go ]  [ Not now ]"


def test_preview_names_other_models_marks_failures_and_cpu_vram():
    plan = replace_plan(PICKER_1, modes("ollama:qwen3.8,orion", "exclusive", "none"))
    text = preview(plan, [Check("disk", False, "2 GB free")], [], local=LOCAL)
    assert "qwen3.8, orion on Ollama" in text and "GPU to itself, Ollama closed" in text
    assert "Checks now: disk FAIL (2 GB free)" in text and "Waits meanwhile: none" in text
    cpu = [ln for ln in text.splitlines() if "CPU only" in ln][0]
    assert cpu.rstrip().endswith("-") and "GB" not in cpu


@pytest.mark.parametrize("value", ["3", "false", '"x"', "{ path = \"a\" }"])
def test_inputs_that_are_not_a_list_are_refused_with_a_code(tmp_path, value):
    bad = write_plan(tmp_path, PICKER_1)
    bad.write_text(f"inputs = {value}\n" + bad.read_text(encoding="utf-8").replace("\n[[inputs]]\n", "\n[[x]]\n"),
                   encoding="utf-8")
    with pytest.raises(PlanError) as e:
        load(bad)
    assert e.value.code == "bad_plan"
