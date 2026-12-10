"""The core golden (human-likeness core plan Tasks 8 and 9): the tuning scenario with [life]
availability 6, [life] state, [talk] intent, [talk] situation and [talk] shape on and the beat
off, recorded in golden_core.json (scenario.write_golden_core). Its prompts carry the situation
mode's hard rules, "Right now:" (her clock, where she is and how she feels) just before the
instruction, the situation templates with their lengths from the pipeline (each eligible
answer's drawn reply shape), and the code's block (her want, and how his line lands on her)
after the instruction of every eligible turn.

Re-recorded on 2026-11-16 for DM quality (test_tuning_invariant.py): 14 of its prompts lose the
"Lately" hint that named the chat word "line" as a topic, and the first answer to his question
gains "Answer his question first, plainly, then whatever else."; nothing else moved.

Re-recorded for round 1 task 20: OWN_LIFE_RULE joined the situation rules in all 30 prompts
(test_tuning_invariant.py); nothing else moved.

Recorded since Task 14 (human-likeness round 1) with [talk] episodes and restraint on, as shipped:
it did not move (the scenario gives no member an episode of her own in the block's 30 minutes, and
no line claims a record), so it was not re-recorded."""
import pytest

from tuning.scenario import engine_clock, golden_core, record


@pytest.fixture
def clock():
    return engine_clock()


def test_core_switches_match_the_recorded_core_golden(store, clock, tmp_path):
    """`clock`: the store's own (record's contract), so his lines carry the scenario's time."""
    assert record(store, clock, tmp_path, core=True) == golden_core()
