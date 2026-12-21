import asyncio
import copy
import dataclasses
import os
import typing
from datetime import datetime, timezone

import pytest

import live_guard as _live_guard
from leeroy_mind.personas.io import save_persona
from leeroy_mind.personas.schema import Persona, persona_from_dict
from leeroy_mind.protocol import Member
from dbtemplate import build_template, close_template, open_migrated
from leeroy_mind.storage.rows import MemoryRow
from leeroy_mind.storage.store import Store
from leeroy_mind.testing.fake_clock import FakeClock


def run(coro):
    return asyncio.run(coro)


async def drain(tasks, *, return_exceptions=False):
    """Until every task in `tasks`, a live set that done callbacks shrink, has finished. A
    finished task leaves such a set only on the loop's next turn, and gather() of finished
    tasks returns without yielding: wait on the unfinished ones, or re-reading the set spins
    with the event loop starved. Every task met is judged at the end, a finished one too: as
    gather() would, the first that failed or was cancelled raises, unless return_exceptions."""
    met = {}
    while True:
        current = list(tasks)
        met.update(dict.fromkeys(current))
        if not (pending := [task for task in current if not task.done()]):
            break
        await asyncio.gather(*pending, return_exceptions=True)
    for task in met:
        if (task.cancelled() or task.exception() is not None) and not return_exceptions:
            task.result()  # its CancelledError or its exception


_live_guard.install()


@pytest.hookimpl(optionalhook=True, tryfirst=True)
def pytest_xdist_auto_num_workers(config):
    """Bound collection and SQLite contention on large developer machines.

    Explicit -n N and xdist's environment override remain available. The hook is optional so
    serial pytest also works without pytest-xdist.
    """
    if os.environ.get("PYTEST_XDIST_AUTO_NUM_WORKERS"):
        return None
    return min(8, os.process_cpu_count() or 1)


@pytest.fixture(scope="session", autouse=True)
def migrated_db_template(tmp_path_factory):
    build_template(tmp_path_factory.mktemp("mind-template"))
    yield
    close_template()


@pytest.fixture(autouse=True)
def live_guard(request, tmp_path, monkeypatch):
    """Every test runs with the guard armed (tests/live_guard.py) and with LEEROY_MIND_DATA at a
    tmp dir of its own, so the default data dir is never the owner's mind-data, subprocesses
    included. A test can take this fixture to read the guard."""
    guard = _live_guard.GUARD
    guard.data_dir = tmp_path / "default-mind-data"
    monkeypatch.setenv("LEEROY_MIND_DATA", str(guard.data_dir))
    guard.allowed = frozenset(m.name for m in request.node.iter_markers())
    guard.hits.clear()
    guard.active = True
    try:
        yield guard
    finally:
        guard.active = False
        guard.allowed = frozenset()
    guard.verify()


@pytest.fixture
def clock():
    return FakeClock(datetime(2026, 10, 29, 20, 0, tzinfo=timezone.utc))


@pytest.fixture
def fast_clock():
    """For in-process rigs: settle tasks by yielding, without real socket/thread waits."""
    return FakeClock(datetime(2026, 10, 29, 20, 0, tzinfo=timezone.utc), yields=64)


def unit(i: int) -> list[float]:
    v = [0.0] * 512
    v[i] = 1.0
    return v


def make_mem(**kw) -> MemoryRow:
    base = dict(
        id=None, owner=7, kind="observation", text="Coros pulled early again.",
        t_event=1000, t_created=1000, t_accessed=1000, access_n=0, actors=(), place=None,
        boss_id=None, raid_id=None, importance=5, valence=0.0, source="game",
        evidence=("event:1",))
    base.update(kw)
    return MemoryRow(**base)


@pytest.fixture
def store(tmp_path, clock):
    s = Store(open_migrated(tmp_path / "mind.db"), clock=clock)
    yield s
    s.close()


_REAL_NAMES = ["Sam Carter", "Jo Mercer", "Chris Dale", "Pat Reeve", "Alex Finch"]


def _base_persona_dict(guid: int, name: str) -> dict:
    trait = lambda score, text: {"score": score, "behaviour": text}  # noqa: E731
    return {
        "schema": 1, "guid": guid, "character_name": name, "core": True,
        "identity": {"real_name": _REAL_NAMES[guid % 5], "age": 34, "player_gender": "male",
                     "region": "UK", "accent": "en-gb", "voice": {"base": [], "speed": 1.0}},
        "big_five": {
            "openness": trait(5, "tries new things when asked"),
            "conscientiousness": trait(6, "turns up on time"),
            "extraversion": trait(7, "chats easily in guild"),
            "agreeableness": trait(5, "goes along with most plans"),
            "neuroticism": trait(2, "rarely rattled")},
        "attachment": "secure", "humour": "dry",
        "typing": {"case": "lower", "end_punct": "none", "emoticons": [":)"],
                   "emoticon_rate": 0.1, "abbreviations": {"you": "u"}, "typo_rate": 0.02,
                   "words_per_line": [3, 12], "split_rate": 0.1, "chars_per_sec": 5.0},
        "real_life": {"job": "warehouse supervisor", "rhythm": "early shifts, free evenings",
                      "household": "lives with a flatmate", "money": "comfortable",
                      "sleep": "in bed by midnight", "life_thread": "learning to cook",
                      "birthday": "03-14", "night_owl": False},
        "habits": [],
        "romance": {"stance": "none", "style": None, "jealousy_mode": None, "dial": None},
        "game": {"motivation": "achiever", "thinks_as": "theorycrafter",
                 "wants": ["clear the instance"], "outside_raids": ["dungeons"],
                 "favourite_spot": "the old harbour town", "years_played": 5},
        "play": {"main_spec": "Protection", "off_spec": "Arms", "raid_role": "tank",
                 "skill": "solid", "guild_role": "raider", "officer_title": ""},
        "opinions": ["pulls should be planned", "patch notes are worth reading",
                     "tea beats coffee"],
        "knowledge_gaps": [], "speech_habits": ["says mate a lot"], "likes": ["quiet runs"],
        "dislikes": ["late starts"], "values": ["reliability"], "nevers": ["mocks new players"],
        "secret": "once lost a bet and never mentioned it",
        "sample_lines": [{"text": "ok pulling in 5", "approved": True}],
        "bits": [{"id": f"bit{guid}", "instruction": "mention the weather once in a while",
                  "min_days_between": 3.0, "voice_bit": False, "contexts": ["any"], "lines": 1,
                  "dates": []}],
        "relationships": [], "mock_interview": "",
    }


def _set_leaf(d: dict, leaf: str, value) -> bool:
    hits = [x for x in _walk_dicts(d) if leaf in x]
    if len(hits) != 1:
        raise KeyError(f"{leaf!r} matches {len(hits)} persona fields")
    hits[0][leaf] = value
    return True


def _walk_dicts(d: dict):
    yield d
    for v in d.values():
        if isinstance(v, dict) and v is not d:
            yield from _walk_dicts(v)


_KEEP = {"guid", "character_name", "birthday", "dates", "id", "words_per_line", "schema"}


def _pad(s: str, cap: int) -> str:
    filler = "steady and quietly stubborn about it "
    return (s + " " + filler * (cap // len(filler) + 1))[:cap].rstrip()


def _maximize(cls, d: dict) -> dict:
    hints = typing.get_type_hints(cls)
    for f in dataclasses.fields(cls):
        if f.name in _KEEP or f.name not in d:
            continue
        t, v, m = hints[f.name], d[f.name], f.metadata
        d[f.name] = _max_value(t, v, m)
    return d


def _max_value(t, v, m):
    if typing.get_origin(t) in (typing.Union,) or str(type(t)) == "<class 'types.UnionType'>":
        return v
    origin = typing.get_origin(t)
    if t is str:
        return _pad(v, m.get("max_len") or 300)
    if origin is tuple:
        item_t = typing.get_args(t)[0]
        if not v:
            if dataclasses.is_dataclass(item_t) or typing.get_origin(item_t) is typing.Literal:
                return v
            v = [""]
        n = m.get("max_items") or len(v)
        items = [copy.deepcopy(v[i % len(v)]) for i in range(n)]
        return [_max_value(item_t, x, m) if not dataclasses.is_dataclass(item_t)
                else _maximize(item_t, x) for x in items]
    if origin is dict:
        n = m.get("max_items") or len(v)
        return {f"{'k' * 4}{i}": "v" * 4 for i in range(n)}
    if dataclasses.is_dataclass(t):
        return _maximize(t, v)
    return v


def make_persona(guid: int, name: str, *, maximal: bool = False, **over) -> Persona:
    d = _base_persona_dict(guid, name)
    for leaf, value in over.items():
        _set_leaf(d, leaf, value)
    if maximal:
        _maximize(Persona, d)
        d["identity"]["real_name"] = "Alex" + "q" * 30
        d["bits"][0]["instruction"] = ("BITINSTR " + d["bits"][0]["instruction"])[:300]
        d["sample_lines"][0]["text"] = "SAMPLELINE " + d["sample_lines"][0]["text"][:200]
        d["secret"] = "SECRETTEXT " + d["secret"][:200]
        d["bits"] = [dict(d["bits"][0], id=f"bit{i}") for i in range(len(d["bits"]))]
    return persona_from_dict(d)


TEST_CAST = {101: ("Arkon", 2, 1), 102: ("Belra", 4, 11), 103: ("Coros", 10, 8),
             104: ("Dunna", 3, 2), 105: ("Ebbo", 7, 9)}


def seed_test_cast(store: Store) -> dict[int, Persona]:
    """Cast rows and one stored persona (source "seed", version 1) for guids 101-105."""
    from leeroy_mind.wow import CLASSES, RACES
    store.upsert_cast([Member(guid=g, name=n, race=r, class_=c, gender=0, level=80, rank=3,
                              online=False, map=0, zone=0, spec_tab=-1)
                       for g, (n, r, c) in TEST_CAST.items()], 1000.0)
    out = {}
    for g, (n, r, c) in TEST_CAST.items():
        out[g] = make_persona(g, n)
        save_persona(store, out[g], source="seed", ts=1000.0, race=RACES[r], class_name=CLASSES[c])
    return out


HUMAN = 1
OFFICERS = {102, 104}


def mem(guid, *, online=True, zone=10, level=80, rank=3):
    return Member(guid=guid, name=f"M{guid}", race=1, class_=1, gender=0, level=level, rank=rank,
                  online=online, map=0, zone=zone, spec_tab=-1)


@pytest.fixture(autouse=True)
def _life_unpinned():
    """[life] availability and state are process-wide (life/config.py): every test starts and
    ends at 0 and false, today's behaviour, whatever an engine or the console pinned."""
    from leeroy_mind.life import config as life_config
    life_config.pin(0, False)
    yield
    life_config.pin(0, False)


@pytest.fixture(autouse=True)
def _geography_default():
    """[geography] is process-wide (geography/config.py): every test starts and ends with it
    on, the default, and no [owner] home, whatever an app, a CLI or a test pinned."""
    from leeroy_mind.geography import config as geo_config
    geo_config.pin(True)
    yield
    geo_config.pin(True)


@pytest.fixture(autouse=True)
def _heat_off():
    """[heat] is process-wide while a mind runs (heat/live.py): every test starts and ends with
    it off, today's behaviour, whatever an app or a rig attached."""
    from leeroy_mind.heat import live as heat_live
    heat_live._LIVE = None
    yield
    heat_live._LIVE = None


@pytest.fixture(autouse=True)
def _circle_off():
    """His close circle is process-wide while a mind runs (talk/circle.py, installed by every
    TalkEngine): every test starts and ends with none, anyone may open, whatever an engine or a
    test installed."""
    from leeroy_mind.talk import circle
    circle.install(None)
    yield
    circle.install(None)


@pytest.fixture(autouse=True)
def _pictures_off():
    """The romance ladder skips "picture" unless a test attaches the photo sender."""
    from leeroy_mind.nightly.romance import set_pictures_available
    set_pictures_available(False)
    yield
    set_pictures_available(False)


@pytest.fixture(autouse=True)
def _control_contract():
    """A control endpoint double asked for what the real endpoint refuses or cannot answer
    (leeroy_mind.testing.control) fails the test that asked, even when the console swallowed
    the refusal."""
    from leeroy_mind.testing import control
    control.breaches.clear()
    yield
    control.verify()


@pytest.fixture(autouse=True)
def _coherence_switches():
    """[talk] coherence's module switches (LifeService.configure sets them from a rig's config)
    start every test off, as the default has them; a test of the switch turns them on
    (the `coherent` fixture, or a rig with coherence=True)."""
    from leeroy_mind.guards import pronouns
    from leeroy_mind.life import day, interrupt
    day.COHERENT = interrupt.COHERENT = pronouns.COHERENT = False
    yield
    day.COHERENT = interrupt.COHERENT = pronouns.COHERENT = False


@pytest.fixture(autouse=True)
def _worldserver_listening(monkeypatch):
    """GpuControl's worldserver check (gpucontrol.world_server_listening) reads the live
    worldserver.conf and dials its port: every test sees the worldserver listening, so a bridge
    that is down still leaves his presence unknown, as before the check; a test of the rule sets
    app.gpu.world_listening itself."""
    from leeroy_mind import gpucontrol
    monkeypatch.setattr(gpucontrol, "world_server_listening", lambda conf=None: True)


@pytest.fixture
def coherent():
    """[talk] coherence's module switches on for one test (the pure readers: job shapes, her
    own boss, "tell X he")."""
    from leeroy_mind.guards import pronouns
    from leeroy_mind.life import day, interrupt
    day.COHERENT = interrupt.COHERENT = pronouns.COHERENT = True
