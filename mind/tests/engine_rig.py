"""A test rig for the talk engine: the five-member test cast online, the human (guid 1,
"Testmage", called Zan, he/him, the guild master, with an invented real name), a FakeLLM that
answers like the live model (OrionLLM) behind a real LLMScheduler and Recall, and a recording
`send`. Tests drive time with the FakeClock, from a coroutine or through the Rig's sync helpers."""
import asyncio
import itertools
import random
import re
import sqlite3
import time
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone

from conftest import HUMAN, OFFICERS, TEST_CAST, make_persona, seed_test_cast
from shipped_off import off
from leeroy_mind.config import HumanCfg, RomanceCfg, TalkCfg, load_config
from leeroy_mind.library.chunks import Chunk
from leeroy_mind.llm.scheduler import LLMScheduler
from leeroy_mind.memory.recall import Recall
from leeroy_mind.memory.writer import Embedder
from leeroy_mind.personas.io import PersonaCache, save_persona
from leeroy_mind.protocol import Ack, Boss, Cast, Chat, Emote, Group, Hello, Member, Say
from leeroy_mind.talk.engine import TalkEngine
from leeroy_mind.talk.raid import RaidState
from leeroy_mind.talk.world import WorldView
from leeroy_mind.testing.fake_clock import FakeClock
from leeroy_mind.testing.fake_llm import FakeLLM
from leeroy_mind.wow import CLASSES, RACES
from leeroy_mind.testing.wire import WireContract

HUMAN_NAME = "Testmage"
NICK = "Zan"
REAL = "Quillon"  # invented: the owner's real name lives only in his local mind.toml
OVERLAY = "LOCAL-OVERLAY"  # stands in for the owner's local romance_explicit.txt
# The owner's own dial, which the engine tests were written at; the public default (3) is the
# template's, and a test of it passes dial=3.
ROMANCE_DIAL = 9
RAID = (HUMAN, 101, 102, 103, 104, 105)


_CHUNK_IDS = itertools.count(1)


def chunk(title: str, text: str, *, kind: str = "lore", source: str = "wiki", section: str = "",
          instance: str | None = None, url: str | None = None) -> Chunk:
    """A library chunk as Library.search returns one, with invented text."""
    return Chunk(id=next(_CHUNK_IDS), source=source, kind=kind, title=title, section=section,
                 text=text, url=url, license="CC BY-SA 4.0" if source == "wiki" else None,
                 map_id=None, instance=instance, ref_ids=(), t_created=0)


class FakeLibrary:
    """The library as the talk engine uses it (search, search_text, titled, strategy_for), with
    canned chunks and a record of every call. search waits for `gate` when given; `fail` and
    `text_fail` make search and search_text raise a database error. `named`: the chunks titled
    finds (by title, "The" and a "(...)" qualifier aside). `strategy`: the page strategy_for
    gives any boss, or a {boss: page} dict."""

    def __init__(self, chunks=(), *, strategy=(), named=(), gate=None, fail=False,
                 text_fail=False):
        self.chunks, self.named = list(chunks), list(named)
        self.strategy = dict(strategy) if isinstance(strategy, dict) else list(strategy)
        self.gate, self.fail, self.text_fail = gate, fail, text_fail
        self.searches: list[dict] = []
        self.text_searches: list[dict] = []
        self.titled_calls: list[tuple[list[str], list[str] | None]] = []
        self.strategy_calls: list[tuple[str, str | None]] = []
        self.closed = False

    async def search(self, query, k=5, kinds=None, *, llm=None, priority=None):
        self.searches.append({"query": query, "k": k, "kinds": kinds, "llm": llm,
                              "priority": priority})
        if self.gate is not None:
            await self.gate.wait()
        if self.fail:
            raise sqlite3.OperationalError("database disk image is malformed")
        return self.chunks[:k]

    def search_text(self, query, k=5, kinds=None):
        self.text_searches.append({"query": query, "k": k, "kinds": kinds})
        if self.text_fail:
            raise sqlite3.OperationalError("database disk image is malformed")
        return self.chunks[:k]

    def titled(self, names, kinds=None, *, limit=60):
        names = [" ".join(n.casefold().split()) for n in names]
        self.titled_calls.append((names, None if kinds is None else list(kinds)))

        def bare(title: str) -> str:
            t = re.sub(r"\s*\([^()]*\)$", "", title).casefold()
            return t[4:] if t.startswith("the ") else t
        return [c for c in self.named if bare(c.title) in names
                and (kinds is None or c.kind in kinds)][:limit]

    def strategy_for(self, boss_name, instance=None):
        self.strategy_calls.append((boss_name, instance))
        if isinstance(self.strategy, dict):
            return list(self.strategy.get(boss_name, ()))
        return list(self.strategy)

    def close(self):
        self.closed = True


class OrionLLM(FakeLLM):
    """FakeLLM as the live model answers (CLAUDE.md): a request that does not turn thinking
    off gets empty content, so a call site that forgets think=False leaves the guild silent
    and the engine tests fail."""

    async def chat(self, model, messages, *, options, think=None, **kw):
        result = await super().chat(model, messages, options=options, think=think, **kw)
        return result if think is False else replace(result, text="")

    def set_script(self, script) -> None:
        """What the model answers from now on: a script(model, messages)."""
        self._script = script


def engine_clock() -> FakeClock:
    """The conftest clock's start, settling each step by yielding: the engine's tasks do no
    real I/O (FakeLLM, the recording send), so no real time has to pass."""
    return FakeClock(datetime(2026, 10, 29, 20, 0, tzinfo=timezone.utc), yields=64)


class HeldReads:
    """awareness's mind.db reads held on their worker thread until the fake clock passes a time
    (#749): a loaded runner's slow worker, made deterministic. `hold(clock, seconds)` starts the
    hold; `escaped` says its real-time escape ended one instead, so a turn that passed was slow."""

    def __init__(self, monkeypatch, escape_s: float = 5.0):
        from leeroy_mind.talk import awareness
        self.clock, self.until, self.escaped = None, None, False
        real = awareness.read_only

        def read_only(*args, **kw):
            stop = time.monotonic() + escape_s  # a red never leaves the worker blocked
            while self.until is not None and self.clock.now() < self.until:
                if time.monotonic() >= stop:
                    self.escaped = True
                    break
                time.sleep(0.005)
            return real(*args, **kw)
        monkeypatch.setattr(awareness, "read_only", read_only)

    def hold(self, clock, seconds: float) -> None:
        self.clock, self.until = clock, clock.now() + seconds


FAR_S = 3600.0  # a deadline no wait in run_to_end reaches


async def run_to_end(r, turn, meta, *, advance=None):
    """Run a turn to its end and return its lines, as tests/guards/test_live.py's speak() does
    (#749). A turn that reads mind.db on a worker thread (awareness, the live review) waits on real
    time while the fake clock moves: a fixed advance is then a real-time budget, and the clock runs
    on past the turn's deadline. So a turn that names no deadline gets one no wait here reaches,
    and the clock goes on, 2.5 s at a time, until the turn is done. `advance` moves the clock: the
    rig's by default, whose steps sleep real time when the clock's `_yields` is 0. On a yields
    clock (engine_clock()) a turn with no thread read settles by yields alone, so the default is
    harmless there; a turn with one needs real_steps(r)."""
    advance = advance or r.advance
    if turn.deadline <= 0:
        turn.deadline = r.clock.now() + FAR_S
    task = asyncio.create_task(r.engine._speak(turn, meta))
    for _ in range(640):  # 1600 fake seconds at most
        if task.done():
            break
        await advance(2.5)
    assert task.done(), f"turn still running at fake time {r.clock.now()}: {task}"
    return task.result()


def real_steps(r, real_s: float = 0.005):
    """An `advance` for run_to_end on a yields clock, whose steps pass no real time: the rig's
    advance, then `real_s` of real time for the store's reader thread. One sleep a call, not one a
    fake second: Windows rounds each sleep up to its 15.6 ms timer tick."""
    async def advance(seconds):
        await r.advance(seconds)
        await asyncio.sleep(real_s)
    return advance


class Sent:
    """The recording `send`: every command with the FakeClock time it went out. `ack(cmd)`
    returns (ok, error) or raises a bridge error."""

    def __init__(self, clock, ack=None):
        self.clock = clock
        self.ack = ack
        self.log: list[tuple[float, object]] = []
        self.wire = WireContract()  # the engine's says and emotes go out as BridgeClient.send(cmd)

    async def __call__(self, cmd):
        cmd_id, refusal = self.wire.send(cmd, preserve_id=False)
        self.log.append((self.clock.now(), cmd))
        ok, error = (False, refusal) if refusal else self.ack(cmd) if self.ack is not None else (True, "")
        return Ack(ts=0, id=cmd_id, ok=ok, error=error)

    def timed_says(self) -> list[tuple[float, Say]]:
        return [(t, c) for t, c in self.log if isinstance(c, Say)]

    def says(self) -> list[Say]:
        return [c for _, c in self.timed_says()]

    def emotes(self) -> list[Emote]:
        return [c for _, c in self.log if isinstance(c, Emote)]


@dataclass
class Rig:
    engine: TalkEngine
    store: object
    world: WorldView
    raid: RaidState
    llm: FakeLLM
    sent: Sent
    clock: object
    cfg: object
    _runner: asyncio.Runner | None = field(default=None, repr=False)

    async def advance(self, seconds: float, step: float = 1.0) -> None:
        await self.clock.advance(seconds, step)

    async def session(self) -> int:
        """What the app does at the human's login: a stored session, then the engine's."""
        sid = self.store.start_session(self.clock.now())
        await self.engine.start_session(sid)
        return sid

    async def human(self, text: str, channel: str = "guild", to_guid: int = 0, zone: int = 10):
        """What the app does with the human's line: store it, add it to the world, then the
        engine."""
        ev = Chat(ts=0, channel=channel, from_guid=HUMAN, from_name=HUMAN_NAME, to_guid=to_guid,
                  text=text, map=0, zone=zone)
        line_id = self.store.insert_chat_line(ev, session_id=None, origin="human")
        row = self.store.chat_lines([line_id])[0]
        self.world.add_line(row, self.clock.now())
        await self.engine.on_human_chat(row)
        return row

    async def event(self, ev) -> None:
        """What the app does with a game event: the world, the raid state, then the engine."""
        now = self.clock.now()
        self.world.apply(ev, now)
        if isinstance(ev, Group):
            self.raid.on_group(ev)
        if isinstance(ev, Boss):
            self.raid.on_boss(ev, now)
        await self.engine.on_event(ev, now)

    def chat_calls(self) -> list[dict]:
        return [c for c in self.llm.calls if "messages" in c]

    def prompts(self) -> list[str]:
        """Each live prompt as one text: the system message, then the user message."""
        return ["\n\n".join(m["content"] for m in c["messages"]) for c in self.chat_calls()]

    def utterances(self) -> list:
        return self.store.conn.execute(
            "SELECT guid, channel, kind, text, dropped FROM utterance ORDER BY id").fetchall()

    def sent_kinds(self) -> list[tuple[int, str]]:
        return [(u["guid"], u["kind"]) for u in self.utterances() if u["dropped"] is None]

    # -- the sync driver: one event loop for the rig's whole life, so the engine's tasks, locks
    # and scheduler carry over from one step to the next; close() ends it and cancels what is
    # left. For sync tests; a test inside its own coroutine uses the async methods above.

    def sync(self, coro):
        """Run `coro` to its end on the rig's own event loop."""
        if self._runner is None:
            self._runner = asyncio.Runner()
        return self._runner.run(coro)

    def script(self, *replies: str) -> None:
        """The model's next replies, in order; the last one repeats once the others are used."""
        left = list(replies)

        def answer(model, messages):
            return left.pop(0) if len(left) > 1 else left[0]
        self.llm.set_script(answer)

    def line_from_him(self, text: str, channel: str = "guild", to_guid: int = 0):
        """His line, as the app hands it to the engine (Rig.human); the engine's answers wait
        for run()."""
        return self.sync(self.human(text, channel=channel, to_guid=to_guid))

    def whisper_from_him(self, guid: int, text: str):
        """His whisper to member `guid`."""
        return self.line_from_him(text, channel="whisper", to_guid=guid)

    def run(self, seconds: float = 40.0, step: float = 1.0) -> None:
        """Let `seconds` of FakeClock time pass, so the turns waiting in it are said."""
        self.sync(self.advance(seconds, step))

    def speak_turn(self, turn, seconds: float = 40.0) -> list[str]:
        """One turn through the whole pipeline (TalkEngine.speak): the lines sent."""
        async def go():
            task = asyncio.create_task(self.engine.speak(turn))
            await self.advance(seconds)
            assert task.done()
            return task.result()
        return self.sync(go())

    def last_user(self) -> str:
        """The user message of the latest live prompt."""
        return self.chat_calls()[-1]["messages"][-1]["content"]

    def close(self) -> None:
        if self._runner is not None:
            self._runner.close()
            self._runner = None


def numbered(template: str = "line {n} from me"):
    """A FakeLLM script whose replies differ (no repeat tells when one member talks a lot)."""
    count = [0]

    def script(model, messages):
        count[0] += 1
        return template.format(n=count[0])
    return script


def save_member(store, guid: int, **over) -> None:
    """Store a test-cast persona with fields changed, e.g. player_gender="female",
    stance="drawn", jealousy_mode="teaser"."""
    name, race, cls = TEST_CAST[guid]
    save_persona(store, make_persona(guid, name, **over), source="seed", ts=1000.0,
                 race=RACES[race], class_name=CLASSES[cls])


def make_rig(store, clock, data_dir, *, reply: str = "fair enough", script=None, seed: int = 1,
             ack=None, gate=None, online=tuple(TEST_CAST), chattiness: int = 4,
             jealousy: int = 5, real_name: str = REAL, send=None, library=None,
             dial: int = ROMANCE_DIAL, items=None,
             greeters: tuple[int, int] | None = None, beat: bool = False,
             availability: int = 0, life_state: bool = False, intent: bool = False,
             situation: bool = False, romance_realism: bool = False, shape: bool = False,
             dm_mirror: int = 5, coherence: bool = False,
             coherence_length: bool = False, wow_grounding: bool = False,
             wow_topic: bool = False, episodes: bool = False, restraint: bool = False) -> Rig:
    """A fresh engine over `store` (the test cast is seeded if the store has no personas).
    The FakeLLM answers `reply` unless a `script` is given; `send` replaces the recording
    send; `library` (a FakeLibrary) gives the engine the library's facts; `dial` is the
    owner's romance dial (ROMANCE_DIAL unless a test says otherwise); `items` its item
    links (an ItemLinker). `greeters` (lo, hi): every login greeted by that many members, all
    through the model, as the greeting tests were written (before 2026-11-15's 0-2 draw and
    plain hellos, which test_orbit.py covers). `beat`: [talk] think_private, the beat before
    an answer to his whisper or DM (talk/beat.py); off unless a test asks, so every other test's
    requests and scripted replies are the ones it was written for (tests/test_think_private.py
    and the tuning goldens cover the beat). `availability` and `life_state`: [life] availability
    and state (life/service.py), 0 and off unless a test asks, so every other test's timing is
    today's (tests/life/test_game_presence.py covers them). `intent` and `situation`: [talk]
    intent and situation (core plan Task 8), off unless a test asks (tests/life/test_compose_life.py
    and the core golden, golden_core.json, cover them). `romance_realism`: [romance] realism
    (talk/romance.py REALISM_LEAD), off unless a test asks (tests/test_romance_realism.py).
    `shape` and `dm_mirror`: [talk] shape and dm_mirror (core plan Task 9), off and 5 unless a
    test asks (tests/life/test_shape_pipeline.py and the core golden cover them). `coherence`:
    [talk] coherence, off unless a test asks (tests/test_position.py); `coherence_length`: [talk]
    coherence_length, the length rule, off unless a test asks (tests/test_length.py,
    tests/test_coherence_split.py). `wow_grounding`: [talk] wow_grounding (talk/grounding.py), on
    by default in mind.toml but off here unless a test asks, so every other test's prompts are
    the ones it was written for (tests/test_wow_grounding_pipeline.py and the WoW golden,
    golden_wow.json, cover it). `wow_topic`: [talk] wow_topic (talk/wowtopic.py), on by default
    in mind.toml but off here unless a test asks, likewise (tests/test_wow_topic_pipeline.py and
    the WoW golden cover it). `episodes` and `restraint`: [talk] episodes (the "What just happened"
    block, talk/episodes.py) and [talk] restraint (talk/restraint.py), on by default in code but off
    here unless a test asks, likewise (tests/test_happened_pipeline.py covers them). Every other
    switch that defaults on since 2026-11-25 is off here, in the config and in a mind.toml the rig
    writes when `data_dir` has none (tests/shipped_off.py), so every test's turns are the ones it
    was written for."""
    if not (data_dir / "mind.toml").exists():
        data_dir.mkdir(parents=True, exist_ok=True)
        (data_dir / "mind.toml").write_text(off(), encoding="utf-8")
    if not store.persona_versions():
        seed_test_cast(store)
    store.upsert_cast([Member(guid=HUMAN, name=HUMAN_NAME, race=1, class_=8, gender=0, level=80,
                              rank=0, online=True, map=0, zone=10, spec_tab=-1)], 1000.0)
    prompts = data_dir / "prompts"  # the owner's explicit wording lives in a local overlay
    prompts.mkdir(parents=True, exist_ok=True)
    (prompts / "romance_explicit.txt").write_text(OVERLAY + "\n", encoding="utf-8")
    base = load_config(data_dir / "absent.toml")
    cfg = replace(base, talk=TalkCfg(chattiness, base.talk.raid_rule, think_private=beat,
                                       intent=intent, situation=situation, shape=shape,
                                       dm_mirror=dm_mirror, coherence=coherence,
                                       coherence_length=coherence_length,
                                       wow_grounding=wow_grounding, wow_topic=wow_topic,
                                       episodes=episodes, restraint=restraint,
                                       aware=False, realism=False, combat_quiet=False, fight_silence=False,
                                       texture=False, recall_diversity=False),
                  romance=RomanceCfg(dial, jealousy, activities=False, realism=romance_realism),
                  human=HumanCfg(NICK, real_name, "he"),
                  life=replace(base.life, availability=availability, state=life_state,
                               day_plans=False, dungeons=False))
    world = WorldView(is_officer=lambda g: g in OFFICERS)
    now = clock.now()
    world.apply(Hello(ts=0, server="mod-leeroy", version="0.1.0", guild_id=21,
                      human_guid=HUMAN), now)
    world.apply(Cast(ts=0, members=tuple(
        Member(guid=g, name=n, race=r, class_=c, gender=0, level=80, rank=3, online=g in online,
               map=0, zone=10, spec_tab=-1) for g, (n, r, c) in TEST_CAST.items())), now)
    personas = PersonaCache(store)
    raid = RaidState(world=world, personas=personas.get, clock=clock)
    llm = OrionLLM(script or (lambda model, messages: reply), gate=gate)
    scheduler = LLMScheduler(llm, clock=clock)
    recall = Recall(store, Embedder(scheduler, cfg.models.embedding), clock,
                    tau_days=cfg.memory.depth_days)
    sent = Sent(clock, ack)
    engine = TalkEngine(store=store, world=world, raid=raid, recall=recall, scheduler=scheduler,
                        personas=personas, cfg=cfg, data_dir=data_dir, clock=clock,
                        rng=random.Random(seed), send=send or sent, human_guid=HUMAN,
                        library=library, items=items)
    if greeters is not None:
        engine.greeter_draw = lambda rng: rng.randint(*greeters)
        engine.plain_hello_p = 0.0
    return Rig(engine, store, world, raid, llm, sent, clock, cfg)
