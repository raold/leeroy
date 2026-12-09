"""The first invariant: with no tuning rows (or only rows that reach nobody), every prompt, weight
and decision is byte-for-byte what it was before tuning existed. golden_prompts.json was recorded
by scenario.py with the code from before tuning touched talk.

The beat before an answer to his whisper or DM ([talk] think_private, talk/beat.py, 2026-11-16)
adds a request and three or four lines after such an answer's instruction: golden_prompts.json
records the scenario with it off, and golden_beat.json (scenario.record_beat) holds those
answers' requests with it on. No other turn's prompt changes.

Both were re-recorded on 2026-11-16 for DM quality (owner's live DM test), no tuning involved:
golden_prompts.json because the "Lately you've..." hint names content words only (the scenario's
"brought up the line N times" named a chat word, so those hints are gone) and an answer to his
question that nobody answered yet reads "Answer his question first, plainly, then whatever
else." (the first answer to his "anyone know what gear a tank should chase first?"; his
pushback "what are you talking about?" keeps its own "Answer him plainly"); golden_beat.json
because `use` is described as only for an item that bears directly on his last line, and can
only be null when nothing is offered. golden_romance.json ([romance] realism) moved the same way
as golden_prompts.json (26 hints gone, 1 answer first). No other wording moved.

Re-recorded on 2026-12-09 for round 1 task 15 (no tuning involved): in golden_core.json and
golden_voice.json ("core") the DM shape-line word count in 2 prompts each moved 19 -> 13, because
`dm_words_for` now mirrors his length without inflating it (13, not 12: a line of his that asks is
sized as at least MID_HIS words). Nothing else moved.

Round 1 task 19 (2026-12-09, restraint's asides, vocatives and hedges steps) re-recorded nothing:
the sent lines of golden_core.json, golden_voice.json's "core" and golden_wow.json (restraint on)
hold no stage direction, vocative or filler hedge, so none moved.

Re-recorded on 2026-12-09 for round 1 task 20 (no tuning involved): golden_core.json and golden_voice.json (both
"plain" and "core"). In every prompt of the situation mode ("core": golden_core.json's 30 and golden_voice.json's
"core" 30) the system rules gain OWN_LIFE_RULE ("Your own life ... comes up only when he asks or it's what
you're talking about.") before the nothing-rule; in golden_voice.json the replies of a member with a sheet lose the
"Unasked, you bring up" line (18 prompts of "plain", 13 of "core"), because only an opener, a whisper
or a flirt of hers (or a turn that initiates) shows it, and this scenario has none for a voiced member. golden_prompts,
golden_beat, golden_romance and golden_wow did not move (no situation rules, no voice sheet). Nothing else moved.

Round 1 task 21 (members may disagree with each other) re-records nothing: Intent.DISAGREE is drawn only on a
CONTINUE turn between members, and this scenario holds no CONTINUE turn (its 25 "You want to:" lines are answers to him,
REPLY_HUMAN, and one WHISPER of hers to him), so no seeded want draw moved. golden_core.json and golden_beat.json are byte-identical to task 20's."""
import pytest

from conftest import seed_test_cast
from leeroy_mind.personas.io import PersonaCache, load_persona
from leeroy_mind.personas.schema import Persona
from leeroy_mind.tuning import changes as C
from tuning.scenario import (cast, engine_clock, golden, golden_beat, golden_romance, record,
                             record_beat, record_romance)

HUMAN = 1


@pytest.fixture
def clock():
    return engine_clock()


def _pic(store):
    return C.picture(store, {g: load_persona(store, g) for g in store.persona_versions()})


def test_no_tuning_rows_means_identical_prompts_weights_and_lines(store, clock, tmp_path):
    assert record(store, clock, tmp_path) == golden()


def test_the_beat_before_his_whisper_answers_is_its_own_golden(store, clock, tmp_path):
    """Two answers to his whispers with the beat on: the beat's request (its prompt with the
    beat's instruction, format and options) and each line's prompt with "You read it as",
    "It lands", "You want to" (and "Bring in") after its instruction, as golden_beat.json."""
    assert record_beat(store, clock, tmp_path) == golden_beat()


def test_romance_realism_is_its_own_golden(store, clock, tmp_path):
    """[romance] realism on (golden_romance.json): only the turns that carry her romance text or
    show his card change, and they differ from golden_prompts.json; off is the golden above."""
    got = record_romance(store, clock, tmp_path)
    assert got == golden_romance()
    assert got["prompts"] != golden()["prompts"]


def test_rows_that_reach_nobody_change_nothing(store, clock, tmp_path):
    seed_test_cast(store)
    cast(store)
    store.set_meta("human_guid", str(HUMAN))
    store.conn.commit()
    pic = _pic(store)
    C.save_group(store, None, "nobody", {"gender": ["male"], "stance": ["lust"]},
                 source="cli", now=1.0)
    C.apply_sets(store, [C.Set("group", "1", "talkative", 4),
                         C.Set("member", "101", "talkative", 5),
                         C.Set("member", "102", "argumentative", 8),  # her own value
                         C.Set("member", "103", "humour", 5)], pic, source="cli", now=2.0)
    assert record(store, clock, tmp_path) == golden()


def test_the_cache_hands_out_the_stored_objects_when_nothing_is_set(store):
    seed_test_cast(store)
    cache = PersonaCache(store)
    for g in store.persona_versions():
        assert type(cache.get(g)) is Persona
        assert cache.get(g) is cache.base(g)


def test_a_real_setting_does_change_the_prompts(store, clock, tmp_path):
    """The control: the golden comparison is sensitive to tuning."""
    seed_test_cast(store)
    cast(store)
    store.set_meta("human_guid", str(HUMAN))
    store.conn.commit()
    C.apply_sets(store, [C.Set("group", "everyone", "humour", 4)], _pic(store), source="cli",
                 now=2.0)
    assert record(store, clock, tmp_path)["prompts"] != golden()["prompts"]
