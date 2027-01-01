"""The GPU arbiter (P1c Task 3): HttpOllamaAdmin's requests, the lease that says who may use the
GPU, and the hand-over between the live and the reflection model. Fakes only: the opener that
sends HttpOllamaAdmin's requests is replaced and FakeAdmin stands in for Ollama, so no model is
ever loaded or unloaded."""
import asyncio
import io
import json
import logging
import threading
import time
import urllib.error
import urllib.request
from dataclasses import replace
from urllib.parse import urlsplit

import pytest

from conftest import run
from leeroy_mind.llm.borrow import BorrowGate
from leeroy_mind.llm.client import LLMError
from leeroy_mind.llm.pause import PauseGate
from leeroy_mind.llm.presets import LIVE as LIVE_PRESET
from leeroy_mind.llm.presets import Preset
from leeroy_mind.nightly import gpu
from leeroy_mind.nightly.gpu import GpuArbiter, HttpOllamaAdmin, NullAdmin, norm
from nightly.conftest import FakeAdmin


class Sent(list):
    """What the fake network saw: (path, body) pairs, with the Request objects in .requests, their
    timeouts in .timeouts, the opener that sent each in .openers, the thread of each call in
    .threads and the replies read in .reads."""

    def __init__(self):
        super().__init__()
        self.requests, self.timeouts, self.openers, self.threads = [], [], [], []
        self.reads = 0


class Reply:
    """What the fake returns: a response that reads its bytes and works in a `with`."""

    def __init__(self, raw: bytes, sent: Sent):
        self.raw, self.sent = raw, sent

    def read(self, *args):
        self.sent.reads += 1
        return self.raw

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def capture_urlopen(monkeypatch, ps=None, *, answer=None) -> Sent:
    """Stand in for the network: nothing leaves the process. HttpOllamaAdmin sends through an
    opener of its own, one that ignores the system proxy settings, so this replaces the opener's
    open() and makes urllib.request.urlopen, which follows those settings, fail the test.
    /api/ps answers `ps`, anything else {"done": true}; `answer(path, body)` may instead return
    the raw reply or raise."""
    sent = Sent()

    def fake(opener, req, data=None, timeout=None):
        assert req.data is None or isinstance(req.data, bytes)     # urllib refuses a str body
        path, body = urlsplit(req.full_url).path, (json.loads(req.data) if req.data else None)
        sent.append((path, body))
        sent.requests.append(req)
        sent.timeouts.append(timeout)
        sent.openers.append(opener)
        sent.threads.append(threading.get_ident())
        if answer is not None:
            return Reply(answer(path, body), sent)
        return Reply(json.dumps(ps if path.endswith("/api/ps") else {"done": True}).encode(), sent)

    def no_urlopen(*args, **kw):
        raise AssertionError("urlopen follows the system proxy settings")
    monkeypatch.setattr(urllib.request.OpenerDirector, "open", fake)
    monkeypatch.setattr(urllib.request, "urlopen", no_urlopen)
    return sent


def raising(make):
    """An `answer` for capture_urlopen that raises make() afresh on every call, as a server does
    (an HTTPError's body can be read once)."""
    def answer(path, body):
        raise make()
    return answer


class WatchedAdmin(FakeAdmin):
    """FakeAdmin that notes what `probe()` says at every unload and preload, before it acts."""

    def __init__(self, loaded, probe):
        super().__init__(loaded)
        self.probe, self.seen = probe, []

    async def unload(self, model):
        self.seen.append(("unload", self.probe()))
        await super().unload(model)

    async def preload(self, model, keep_alive, **kw):
        self.seen.append(("preload", self.probe()))
        await super().preload(model, keep_alive, **kw)


class FlakyAdmin(FakeAdmin):
    """FakeAdmin whose unload fails (LLMError) while `down` is set."""

    down = False

    async def unload(self, model):
        if self.down:
            raise LLMError("/api/generate: connection refused")
        await super().unload(model)


class Dispatch:
    """What Task 4's on_event does with the arbiter (PR18): the lease flips inline, in event
    order, and the GPU work of a first lease is a tracked task."""

    def __init__(self, arb):
        self.arb, self.back = arb, None

    async def login(self):
        if self.arb.hold("human"):
            self.back = asyncio.create_task(self.arb.hand_over())

    async def logout(self):
        await self.arb.release_live("human")


# -- HttpOllamaAdmin -----------------------------------------------------------------------------

def test_http_admin_request_shapes(monkeypatch):
    sent = capture_urlopen(monkeypatch, ps={"models": [{"name": "m:tag"}]})   # test-local: records (path, body)
    a = HttpOllamaAdmin("http://localhost:11434")
    assert run(a.loaded_models()) == ["m:tag"]
    run(a.unload("m:tag")); run(a.preload("m:tag", -1))
    assert sent[-2:] == [("/api/generate", {"model": "m:tag", "keep_alive": 0}),
                         ("/api/generate", {"model": "m:tag", "keep_alive": -1})]


def test_http_admin_methods_headers_timeouts_and_reads(monkeypatch):
    sent = capture_urlopen(monkeypatch, ps={"models": []})
    a = HttpOllamaAdmin("http://localhost:11434", timeout=7.5, preload_timeout=99.0)
    run(a.loaded_models()); run(a.unload("m")); run(a.preload("m", "10m"))
    assert sent == [("/api/ps", None), ("/api/generate", {"model": "m", "keep_alive": 0}),
                    ("/api/generate", {"model": "m", "keep_alive": "10m"})]
    assert [r.get_method() for r in sent.requests] == ["GET", "POST", "POST"]
    assert [r.get_header("Content-type") for r in sent.requests] == [None] + ["application/json"] * 2
    assert sent.timeouts == [7.5, 7.5, 99.0]        # a load gets a wait of its own
    assert sent.reads == 3                  # a call returns only once Ollama has answered in full
    default = capture_urlopen(monkeypatch, ps={"models": []})
    d = HttpOllamaAdmin("http://localhost:11434")
    run(d.loaded_models()); run(d.unload("m")); run(d.preload("m", -1))
    assert default.timeouts == [30.0, 30.0, 120.0]


def test_http_admin_loaded_rows_carry_size(monkeypatch):
    capture_urlopen(monkeypatch, ps={"models": [
        {"name": "a:1", "size": 19_000_000_000, "size_vram": 18_000_000_000},
        {"name": "b:1", "size_vram": 5}, {"name": "c:1", "size": "big"}, {"name": "d:1", "size": True}]})
    rows = run(HttpOllamaAdmin("http://localhost:11434").loaded())
    assert rows[0] == {"name": "a:1", "size": 19_000_000_000, "size_vram": 18_000_000_000}
    assert [r["size"] for r in rows[1:]] == [0, 0, 0] and rows[1]["size_vram"] == 5


def test_http_admin_gives_the_digest_of_a_model_it_lists(monkeypatch):
    tags = [{"name": "a:q4", "digest": "ab" * 32}, {"name": "b:latest", "digest": "sha256:" + "cd" * 32},
            {"name": "c:1", "digest": "../x"}]
    sent = capture_urlopen(monkeypatch, answer=lambda path, body: json.dumps({"models": tags}).encode())
    a = HttpOllamaAdmin("http://localhost:11434", timeout=7.5)
    assert [run(a.digest(m)) for m in ("a:q4", "b", "a")] == ["ab" * 32, "cd" * 32, None]
    assert sent == [("/api/tags", None)] * 3 and sent.timeouts == [7.5] * 3
    with pytest.raises(LLMError):
        run(a.digest("c:1"))
    for raw in (b"no json", b"[]", b"{}", b'{"models": [{"name": "a:q4"}]}'):
        capture_urlopen(monkeypatch, answer=lambda path, body: raw)
        with pytest.raises(LLMError):
            run(a.digest("a:q4"))


def test_http_admin_preload_options_ride_along_only_when_given(monkeypatch):
    sent = capture_urlopen(monkeypatch)
    a = HttpOllamaAdmin("http://localhost:11434")
    run(a.preload("m", -1, options={"num_ctx": 4096}))
    run(a.preload("m", -1, options=None)); run(a.preload("m", -1, options={})); run(a.preload("m", -1))
    plain = ("/api/generate", {"model": "m", "keep_alive": -1})
    assert sent == [("/api/generate", {"model": "m", "keep_alive": -1, "options": {"num_ctx": 4096}}),
                    plain, plain, plain]


def test_http_admin_sends_through_an_opener_that_ignores_the_system_proxy(monkeypatch):
    for var in ("HTTP_PROXY", "http_proxy", "HTTPS_PROXY", "https_proxy"):
        monkeypatch.setenv(var, "http://proxy.invalid:3128")
    sent = capture_urlopen(monkeypatch, ps={"models": []})
    run(HttpOllamaAdmin("http://localhost:11434").loaded_models())
    # A default opener would hold a ProxyHandler built from those variables; ProxyHandler({})
    # keeps it out, and registers nothing itself.
    assert [h for h in sent.openers[0].handlers if isinstance(h, urllib.request.ProxyHandler)] == []


@pytest.mark.parametrize("base, path", [("http://localhost:11434/", "/api/ps"),
                                        ("http://host/ollama", "/ollama/api/ps"),
                                        ("http://host/ollama/", "/ollama/api/ps")])
def test_http_admin_joins_base_url_and_path(monkeypatch, base, path):
    sent = capture_urlopen(monkeypatch, ps={"models": []})
    run(HttpOllamaAdmin(base).loaded_models())
    assert sent[0][0] == path


@pytest.mark.parametrize("ps, names", [
    ({}, []), ({"models": None}, []), ({"models": []}, []),
    ({"models": [{"name": "a:1"}, {"model": "b:1"}, "junk", {"name": 5}, {"name": "c:2"}]},
     ["a:1", "c:2"])])
def test_http_admin_loaded_models_reads_the_names(monkeypatch, ps, names):
    capture_urlopen(monkeypatch, ps=ps)
    assert run(HttpOllamaAdmin("http://localhost:11434").loaded_models()) == names


def test_http_admin_failures_are_llm_errors(monkeypatch):
    refused = lambda: urllib.error.URLError(ConnectionRefusedError(10061, "refused"))
    timed_out = lambda: TimeoutError("timed out")
    not_pulled = lambda: urllib.error.HTTPError(
        "http://localhost:11434/api/generate", 404, "Not Found", {},
        io.BytesIO(b'{"error": "model \'x\' not found"}'))
    a = HttpOllamaAdmin("http://localhost:11434")
    for make, call, needle in ((refused, a.loaded_models, "/api/ps: .*refused"),
                               (timed_out, a.loaded_models, "/api/ps: timed out"),
                               (not_pulled, lambda: a.preload("x", -1),
                                "/api/generate: HTTP 404 .*model 'x' not found"),
                               (not_pulled, lambda: a.unload("x"), "HTTP 404 .*not found")):
        capture_urlopen(monkeypatch, answer=raising(make))
        with pytest.raises(LLMError, match=needle):
            run(call())
    for raw, needle in ((b"<html>", "not JSON"), (b"[]", "not an object")):
        capture_urlopen(monkeypatch, answer=lambda path, body, raw=raw: raw)
        with pytest.raises(LLMError, match=needle):
            run(a.loaded_models())


def test_http_admin_waits_for_ollama_off_the_event_loop(monkeypatch):
    sent = capture_urlopen(monkeypatch, ps={"models": []})

    async def go():
        await HttpOllamaAdmin("http://localhost:11434").loaded_models()
        return threading.get_ident()
    loop_thread = run(go())
    assert len(sent.threads) == 1 and sent.threads[0] != loop_thread


def test_norm_adds_the_default_tag_only_to_a_name_without_one():
    assert norm("m") == "m:latest" and norm("m:tag") == "m:tag"
    assert norm("hf.co/a/b") == "hf.co/a/b:latest" and norm("hf.co/a/b:IQ4_XS") == "hf.co/a/b:IQ4_XS"
    assert norm("localhost:5000/m") == "localhost:5000/m:latest"        # a registry port is no tag
    assert norm("localhost:5000/m:v1") == "localhost:5000/m:v1"


# -- GpuArbiter ----------------------------------------------------------------------------------

def test_login_preempts_then_unloads_then_preloads(h):
    order = []
    admin = FakeAdmin([h.REFL, h.EMB]); admin.calls = order
    arb = GpuArbiter(admin, h.settings)
    async def preempt(): order.append(("preempt",))
    arb.set_preempt(preempt)
    run(arb.acquire_live("human"))
    assert order == [("preempt",), ("unload", h.REFL), ("preload", h.LIVE, -1)] and not arb.reflection_allowed()


def test_holders_and_release(h):
    admin = FakeAdmin([h.EMB]); arb = GpuArbiter(admin, h.settings)
    async def go():
        async def noop(): pass
        arb.set_preempt(noop)
        await arb.acquire_live("human"); n = len(admin.calls)
        await arb.acquire_live("offline_raid"); assert len(admin.calls) == n
        await arb.release_live("human"); assert not arb.reflection_allowed()
        await arb.release_live("offline_raid"); assert arb.reflection_allowed()
    run(go())


def test_ensure_model_and_foreign(h):
    admin = FakeAdmin([h.LIVE, h.EMB, h.REFL]); arb = GpuArbiter(admin, h.settings)
    run(arb.ensure_model(h.REFL))
    assert admin.calls == [("unload", h.LIVE)]
    admin.loaded.append(h.LIVE)                     # mod-ollama-chat reloads the live model mid-stage
    assert run(arb.foreign_models(h.REFL)) == [h.LIVE]


def test_the_arbiter_exposes_its_admin_and_hands_over_without_a_preempt_callback(h):
    admin = FakeAdmin([h.REFL, h.EMB]); arb = GpuArbiter(admin, h.settings)
    assert arb.admin is admin and arb.holders == frozenset() and arb.reflection_allowed()
    run(arb.acquire_live("human"))                  # no set_preempt: nothing to cancel
    assert admin.calls == [("unload", h.REFL), ("preload", h.LIVE, -1)]
    assert admin.loaded == [h.EMB, h.LIVE]


def test_the_hand_back_preloads_the_live_model_at_the_live_context(h):
    admin = FakeAdmin([h.REFL, h.EMB]); arb = GpuArbiter(admin, h.settings)
    run(arb.acquire_live("human"))
    assert admin.calls[-1] == ("preload", h.LIVE, -1)
    # A different num_ctx reloads a model, so the preload must ask for the one live requests use.
    assert admin.preload_options == [{"num_ctx": LIVE_PRESET.options["num_ctx"]}]


def test_the_hand_back_takes_the_context_from_the_live_preset(h, monkeypatch):
    monkeypatch.setattr(gpu, "LIVE_PRESET", Preset(False, {"num_ctx": 2048}))
    admin = FakeAdmin([h.EMB]); arb = GpuArbiter(admin, h.settings)
    run(arb.acquire_live("human"))                  # one source: nothing copied from the preset
    assert admin.preload_options == [{"num_ctx": 2048}]


def test_the_lease_is_held_from_the_start_of_the_hand_over(h):
    seen = []
    admin = WatchedAdmin([h.REFL, h.EMB], lambda: (arb.holders, arb.reflection_allowed()))
    arb = GpuArbiter(admin, h.settings)
    async def preempt(): seen.append(("preempt", arb.holders, arb.reflection_allowed()))
    arb.set_preempt(preempt)
    run(arb.acquire_live("human"))                  # a night must not start while the GPU changes hands
    assert seen == [("preempt", frozenset({"human"}), False)]
    assert admin.seen == [("unload", (frozenset({"human"}), False)),
                          ("preload", (frozenset({"human"}), False))]


def test_only_the_first_holder_hands_over(h):
    admin = FakeAdmin([h.EMB]); arb = GpuArbiter(admin, h.settings); preempts = []
    async def preempt(): preempts.append(1)
    arb.set_preempt(preempt)
    async def go():
        await arb.acquire_live("human")
        assert admin.calls == [("preload", h.LIVE, -1)]      # the reflection model is not loaded
        assert len(preempts) == 1
        await arb.acquire_live("human"); await arb.acquire_live("offline_raid")
        assert admin.calls == [("preload", h.LIVE, -1)] and len(preempts) == 1
        assert arb.holders == {"human", "offline_raid"}
    run(go())


def test_a_holder_is_one_lease_however_often_it_asks(h):
    admin = FakeAdmin([h.EMB]); arb = GpuArbiter(admin, h.settings)
    async def go():
        await arb.acquire_live("human"); n = len(admin.calls)
        await arb.acquire_live("human"); assert len(admin.calls) == n    # hello, then login
        assert arb.holders == {"human"} and type(arb.holders) is frozenset
        await arb.release_live("human"); assert arb.reflection_allowed()  # one logout ends it
        await arb.release_live("human"); await arb.release_live("ghost")  # nobody held these
        assert arb.reflection_allowed() and arb.holders == frozenset()
    run(go())


# -- the lease flips at the call; only the GPU work waits its turn -------------------------------

def test_hold_takes_the_lease_with_no_await_and_names_the_first_holder(h):
    arb = GpuArbiter(FakeAdmin([h.EMB]), h.settings)
    assert arb.hold("human") is True
    assert arb.holders == {"human"} and not arb.reflection_allowed()    # nothing was awaited
    assert arb.hold("offline_raid") is False and arb.hold("human") is False
    assert arb.holders == {"human", "offline_raid"}


def test_a_spawned_hand_back_then_an_inline_logout_leaves_nobody_holding(h):
    admin = FakeAdmin([h.REFL, h.EMB]); arb = GpuArbiter(admin, h.settings); preempts = []
    async def preempt(): preempts.append(1)
    arb.set_preempt(preempt)
    async def go():
        assert arb.hold("human")                            # the login flips the lease inline ...
        back = asyncio.create_task(arb.hand_over())          # ... and the GPU work leaves the dispatcher
        assert arb.holders == {"human"} and not back.done()
        await arb.release_live("human")                      # the logout, inline, before that task has run
        assert arb.holders == frozenset() and arb.reflection_allowed()
        await back
        assert arb.holders == frozenset()                    # the logout was not undone by the late task
        assert admin.calls == [] and preempts == []          # and the lease that ended got no GPU work
    run(go())


def test_a_holders_check_right_after_the_events_sees_the_new_state(h):
    admin = FakeAdmin([h.REFL, h.EMB]); arb = GpuArbiter(admin, h.settings); d = Dispatch(arb)
    async def go():
        await d.logout()                                     # a hello with nobody online
        await d.login()
        assert arb.holders == {"human"} and not d.back.done()      # before the hand-back has run
        await d.back
        assert admin.calls == [("unload", h.REFL), ("preload", h.LIVE, -1)]
        await d.logout(); await d.login()                    # a quick relog
        assert arb.holders == {"human"}
        await d.back
        assert arb.holders == {"human"} and admin.loaded == [h.EMB, h.LIVE]
    run(go())


def test_a_logout_does_not_wait_for_a_hand_over_in_progress(h):
    admin = FakeAdmin([h.REFL, h.EMB]); arb = GpuArbiter(admin, h.settings)
    async def go():
        gate = asyncio.Event()
        async def preempt(): await gate.wait()
        arb.set_preempt(preempt)
        login = asyncio.create_task(arb.acquire_live("human"))
        await asyncio.sleep(0)                      # under way, held at the preempt
        assert arb.holders == {"human"}
        await asyncio.wait_for(arb.release_live("human"), 1)    # the logout does not queue behind it
        assert arb.holders == frozenset() and arb.reflection_allowed()
        relogin = asyncio.create_task(arb.acquire_live("human"))
        await asyncio.sleep(0)
        assert arb.holders == {"human"} and not (login.done() or relogin.done())
        gate.set(); await asyncio.gather(login, relogin)
        assert arb.holders == {"human"} and not arb.reflection_allowed()   # the last word was a login
        assert admin.loaded == [h.EMB, h.LIVE]      # and the GPU ended up with the live model
    run(go())


def test_ensure_model_waits_for_a_hand_over_in_progress(h):
    admin = FakeAdmin([h.LIVE, h.REFL, h.EMB]); arb = GpuArbiter(admin, h.settings)
    async def go():
        gate = asyncio.Event()
        async def preempt(): await gate.wait()
        arb.set_preempt(preempt)
        login = asyncio.create_task(arb.acquire_live("human"))
        await asyncio.sleep(0)
        ensure = asyncio.create_task(arb.ensure_model(h.REFL))
        for _ in range(5): await asyncio.sleep(0)
        assert admin.calls == [] and not ensure.done()          # it takes its turn
        gate.set(); await asyncio.gather(login, ensure)
        assert admin.calls == [("unload", h.REFL), ("preload", h.LIVE, -1), ("unload", h.LIVE)]
    run(go())


def test_a_failed_hand_over_keeps_the_lease_and_frees_the_arbiter(h):
    admin = FlakyAdmin([h.REFL, h.EMB]); admin.down = True
    arb = GpuArbiter(admin, h.settings)
    async def go():
        with pytest.raises(LLMError, match="connection refused"):
            await arb.acquire_live("human")
        assert arb.holders == {"human"} and not arb.reflection_allowed()   # he is online all the same
        admin.down = False
        await arb.release_live("human"); assert arb.reflection_allowed()   # the lock was let go
        await arb.ensure_model(h.LIVE)
        assert admin.calls == [("unload", h.REFL)]
    run(go())


# -- the let-go: the live model after the last lease ends -----------------------------------------

class DownAdmin(FakeAdmin):
    """FakeAdmin whose /api/ps fails (LLMError)."""

    async def loaded_models(self):
        raise LLMError("/api/ps: connection refused")


def test_the_last_release_keeps_the_live_model_ten_more_minutes(h):
    admin = FakeAdmin([h.EMB]); arb = GpuArbiter(admin, h.settings)
    async def go():
        await arb.acquire_live("human")
        await arb.release_live("human"); await arb.settled()
        assert admin.calls == [("preload", h.LIVE, -1), ("preload", h.LIVE, "10m")]
        assert admin.preload_options[-1] == {"num_ctx": LIVE_PRESET.options["num_ctx"]}   # no reload
        assert admin.loaded == [h.EMB, h.LIVE]          # loaded still: a relog finds it
    run(go())


def test_a_release_that_leaves_a_holder_touches_no_model(h):
    admin = FakeAdmin([h.EMB]); arb = GpuArbiter(admin, h.settings)
    async def go():
        await arb.acquire_live("human"); await arb.acquire_live("offline_raid")
        await arb.release_live("human"); await arb.settled()
        assert admin.calls == [("preload", h.LIVE, -1)]  # the raid still holds the pin
        await arb.release_live("ghost"); await arb.settled()
        assert admin.calls == [("preload", h.LIVE, -1)]  # nor does a lease nobody held
    run(go())


def test_the_let_go_never_loads_the_live_model(h):
    admin = FakeAdmin([h.REFL, h.EMB]); arb = GpuArbiter(admin, h.settings)
    async def go():
        assert arb.hold("human")                        # a lease whose hand-over never ran
        await arb.release_live("human"); await arb.settled()
        assert admin.calls == [] and admin.loaded == [h.REFL, h.EMB]
    run(go())


def test_a_relog_before_the_let_go_keeps_the_pin(h):
    admin = FakeAdmin([h.EMB]); arb = GpuArbiter(admin, h.settings); d = Dispatch(arb)
    async def go():
        await d.login(); await d.back
        await d.logout(); await d.login()               # the let-go has not run yet
        await d.back; await arb.settled()
        assert admin.calls == [("preload", h.LIVE, -1), ("preload", h.LIVE, -1)]
    run(go())


def test_the_live_block_lets_the_live_model_go_when_it_ends(h):
    admin = FakeAdmin([h.REFL, h.EMB]); arb = GpuArbiter(admin, h.settings)
    async def go():
        async with arb.live("offline_raid"):
            pass
        await arb.settled()
        assert admin.calls[-1] == ("preload", h.LIVE, "10m")
    run(go())


def test_a_failed_let_go_is_logged_and_frees_the_arbiter(h, caplog):
    admin = DownAdmin([h.LIVE, h.EMB]); arb = GpuArbiter(admin, h.settings)
    async def go():
        assert arb.hold("human")
        await arb.release_live("human"); await arb.settled()
        await asyncio.wait_for(arb.hand_over(), 1)      # nobody holds a lease: it only takes the lock
        assert admin.calls == []
    with caplog.at_level(logging.WARNING, logger="leeroy_mind"):
        run(go())
    assert 'gpu_let_go_failed: error="/api/ps: connection refused"' in caplog.text


# -- live(): the lease for a block, whatever happens to its caller --------------------------------

def test_live_holds_the_lease_for_the_block_and_gives_it_back(h):
    admin = FakeAdmin([h.REFL, h.EMB]); arb = GpuArbiter(admin, h.settings)
    async def go():
        async with arb.live("offline_raid"):
            assert arb.holders == {"offline_raid"} and not arb.reflection_allowed()
            assert admin.calls == [("unload", h.REFL), ("preload", h.LIVE, -1)]    # handed over first
        assert arb.holders == frozenset() and arb.reflection_allowed()
    run(go())


def test_live_gives_the_lease_back_when_the_block_raises(h):
    arb = GpuArbiter(FakeAdmin([h.EMB]), h.settings)
    async def go():
        with pytest.raises(RuntimeError, match="raid crashed"):
            async with arb.live("offline_raid"):
                raise RuntimeError("raid crashed")
        assert arb.reflection_allowed()
    run(go())


def test_live_gives_the_lease_back_when_the_hand_over_fails(h):
    admin = FlakyAdmin([h.REFL, h.EMB]); admin.down = True; arb = GpuArbiter(admin, h.settings)
    async def go():
        ran = []
        with pytest.raises(LLMError):
            async with arb.live("offline_raid"):
                ran.append(1)
        assert ran == [] and arb.reflection_allowed()
    run(go())


def test_live_never_leaks_the_lease_when_its_caller_is_cancelled_mid_hand_over(h):
    admin = FakeAdmin([h.REFL, h.EMB]); arb = GpuArbiter(admin, h.settings)
    async def go():
        gate = asyncio.Event()
        async def preempt(): await gate.wait()
        arb.set_preempt(preempt)
        async def raid():
            async with arb.live("offline_raid"):
                await asyncio.sleep(3600)
        t = asyncio.create_task(raid())
        await asyncio.sleep(0)                      # held at the preempt: the hand-over is under way
        assert arb.holders == {"offline_raid"}
        t.cancel()
        with pytest.raises(asyncio.CancelledError):
            await t
        assert arb.holders == frozenset() and arb.reflection_allowed()
        await asyncio.wait_for(arb.ensure_model(h.LIVE), 5)         # and the lock was let go
    run(go())


def test_a_bare_acquire_that_is_cancelled_keeps_the_lease_until_released(h):
    # The lease counts from the call, so a caller that does not use live() releases in a finally
    # that also covers a failed or cancelled acquire, and puts the acquire inside its try.
    admin = FakeAdmin([h.REFL, h.EMB]); arb = GpuArbiter(admin, h.settings)
    async def go():
        gate = asyncio.Event()
        async def preempt(): await gate.wait()
        arb.set_preempt(preempt)
        t = asyncio.create_task(arb.acquire_live("offline_raid"))
        await asyncio.sleep(0)
        t.cancel()
        with pytest.raises(asyncio.CancelledError):
            await t
        assert arb.holders == {"offline_raid"}                      # held: the caller's finally releases it
        await asyncio.wait_for(arb.ensure_model(h.LIVE), 5)         # the lock was let go
        await arb.release_live("offline_raid")
        assert arb.reflection_allowed()
    run(go())


# -- the preempt callback is bounded -------------------------------------------------------------

def test_a_preempt_callback_that_never_returns_cannot_wedge_the_arbiter(h, caplog):
    admin = FakeAdmin([h.REFL, h.EMB]); arb = GpuArbiter(admin, h.settings, preempt_timeout=0.05)
    async def stuck(): await asyncio.Event().wait()
    arb.set_preempt(stuck)
    async def go():
        await asyncio.wait_for(arb.acquire_live("human"), 5)
        assert admin.calls == [("unload", h.REFL), ("preload", h.LIVE, -1)]   # the GPU still changed hands
        await asyncio.wait_for(arb.ensure_model(h.LIVE), 5)                   # and the lock is free
    with caplog.at_level(logging.WARNING, logger="leeroy_mind"):
        run(go())
    assert "nightly_preempt_timeout: seconds=0.05" in caplog.text


def test_a_preempt_callback_that_swallows_the_deadline_is_still_logged(h, caplog):
    admin = FakeAdmin([h.REFL, h.EMB]); arb = GpuArbiter(admin, h.settings, preempt_timeout=0.05)
    async def swallowing():                 # a cancel_run that suppresses CancelledError
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            pass
    arb.set_preempt(swallowing)
    with caplog.at_level(logging.WARNING, logger="leeroy_mind"):
        run(asyncio.wait_for(arb.acquire_live("human"), 5))
    assert "nightly_preempt_timeout: seconds=0.05" in caplog.text
    assert admin.calls == [("unload", h.REFL), ("preload", h.LIVE, -1)]


def test_a_timeout_raised_by_the_preempt_callback_itself_is_not_its_expiry(h, caplog):
    admin = FakeAdmin([h.REFL, h.EMB]); arb = GpuArbiter(admin, h.settings)
    async def boom(): raise TimeoutError("its own")
    arb.set_preempt(boom)
    with caplog.at_level(logging.WARNING, logger="leeroy_mind"):
        with pytest.raises(TimeoutError, match="its own"):
            run(arb.acquire_live("human"))
    assert "nightly_preempt_timeout" not in caplog.text
    assert admin.calls == [] and arb.holders == {"human"}       # the error stops the hand-over; the lease stays


def test_a_cancel_path_that_calls_back_into_the_arbiter_costs_the_timeout_not_a_wedge(h):
    admin = FakeAdmin([h.REFL, h.EMB]); arb = GpuArbiter(admin, h.settings, preempt_timeout=0.05)
    async def go():
        started = asyncio.Event()
        async def night():
            started.set()
            try:
                await asyncio.sleep(3600)
            finally:
                await arb.ensure_model(h.LIVE)          # a cleanup that calls back into the arbiter
        nt = asyncio.create_task(night()); await started.wait()
        async def cancel_run():
            nt.cancel()
            await asyncio.gather(nt, return_exceptions=True)
        arb.set_preempt(cancel_run)
        await asyncio.wait_for(arb.acquire_live("human"), 5)
        assert ("preload", h.LIVE, -1) in admin.calls
        await asyncio.wait_for(arb.release_live("human"), 1)    # never queued behind the hand-over
        assert arb.reflection_allowed()
        await asyncio.wait_for(asyncio.gather(nt, return_exceptions=True), 5)
        assert nt.done()
    run(go())


# -- ensure_model, foreign_models, names ----------------------------------------------------------

def test_ensure_model_touches_only_the_live_and_reflection_models(h):
    other = "qwen3:8b"
    admin = FakeAdmin([h.LIVE, h.REFL, h.EMB, other]); arb = GpuArbiter(admin, h.settings)
    run(arb.ensure_model(h.LIVE))
    assert admin.calls == [("unload", h.REFL)]
    run(arb.ensure_model(h.REFL))
    assert admin.calls == [("unload", h.REFL), ("unload", h.LIVE)]
    run(arb.ensure_model(h.REFL))
    assert len(admin.calls) == 2                    # nothing else to unload, and it never preloads
    assert admin.loaded == [h.EMB, other]


def test_ensure_model_needs_no_admin_call_when_nothing_is_in_the_way(h):
    admin = FakeAdmin([h.EMB]); arb = GpuArbiter(admin, h.settings)
    run(arb.ensure_model(h.REFL)); run(arb.ensure_model(h.LIVE))
    assert admin.calls == []


def test_nothing_is_swapped_when_the_reflection_model_is_the_live_model(h):
    admin = FakeAdmin([h.LIVE, h.EMB]); arb = GpuArbiter(admin, replace(h.settings, reflection_model=h.LIVE))
    run(arb.acquire_live("human"))
    assert admin.calls == [("preload", h.LIVE, -1)]         # no unload and reload of the one model
    run(arb.ensure_model(h.LIVE))
    assert admin.calls == [("preload", h.LIVE, -1)]
    run(arb.ensure_model(h.EMB))                            # asked for another model, it goes once
    assert admin.calls[1:] == [("unload", h.LIVE)]


def test_names_are_compared_with_their_default_tag(h):
    s = replace(h.settings, reflection_model="deep-model", embedding_model="embed-model")
    admin = FakeAdmin([h.LIVE, "deep-model:latest", "embed-model:latest"]); arb = GpuArbiter(admin, s)
    run(arb.ensure_model(h.LIVE))
    assert admin.calls == [("unload", "deep-model:latest")]        # unloaded under the name Ollama lists
    admin.loaded.append("deep-model:latest")
    assert run(arb.foreign_models("deep-model")) == [h.LIVE]
    assert run(arb.foreign_models(h.LIVE)) == ["deep-model:latest"]
    run(arb.acquire_live("human"))
    assert admin.calls[-2:] == [("unload", "deep-model:latest"), ("preload", h.LIVE, -1)]
    with pytest.raises(gpu.LiveLeaseHeld):
        run(arb.make_room())                                        # he is online: no room
    async def released():
        await arb.release_live("human"); await arb.settled()
        await arb.make_room()
    run(released())                                                 # the embedding model, under its tag, stays
    assert admin.loaded == ["embed-model:latest"]
    bare = GpuArbiter(FakeAdmin(["deep-model", "embed-model"]), s)       # listed without a tag
    assert run(bare.foreign_models("deep-model:latest")) == []
    assert run(bare.foreign_models(None)) == ["deep-model"]


def test_foreign_models_are_what_is_loaded_besides_the_expected_and_the_embedding(h):
    admin = FakeAdmin([h.REFL, h.EMB, h.LIVE, "qwen3:8b"]); arb = GpuArbiter(admin, h.settings)
    assert run(arb.foreign_models(h.REFL)) == [h.LIVE, "qwen3:8b"]
    assert run(arb.foreign_models(h.LIVE)) == [h.REFL, "qwen3:8b"]
    assert run(arb.foreign_models("qwen3:8b")) == [h.REFL, h.LIVE]
    assert admin.calls == []                                        # it only looks
    assert run(GpuArbiter(FakeAdmin([h.REFL, h.EMB]), h.settings).foreign_models(h.REFL)) == []
    assert run(GpuArbiter(FakeAdmin([]), h.settings).foreign_models(h.REFL)) == []
    assert run(arb.foreign_models(None)) == [h.REFL, h.LIVE, "qwen3:8b"]     # an image stage expects none
    assert run(GpuArbiter(FakeAdmin([h.EMB]), h.settings).foreign_models(None)) == []
    assert admin.calls == []


# -- make_room: a stage that takes the whole GPU ---------------------------------------------------

def test_make_room_unloads_every_chat_model_and_keeps_the_embedding(h):
    # Ruling (Task 9): every model Ollama lists but the embedding model, a foreign one too, since
    # a chat model loaded at night takes the same VRAM as the night's own
    admin = FakeAdmin([h.LIVE, h.REFL, h.EMB, "other:latest"])
    arb = GpuArbiter(admin, h.settings)
    run(arb.make_room())
    assert admin.loaded == [h.EMB] and ("unload", h.EMB) not in admin.calls
    # the live model goes last, so a lease that arrives meanwhile finds it still loaded
    assert admin.calls == [("unload", h.REFL), ("unload", "other:latest"), ("unload", h.LIVE)]
    assert admin.preload_options == []                                  # it loads nothing
    run(arb.make_room())                                                # nothing more in the way
    assert len(admin.calls) == 3 and set(arb._managed) == {norm(h.LIVE), norm(h.REFL)}
    admin.loaded += [h.LIVE, "other:latest"]                            # mod-ollama-chat and another, mid-stage
    assert run(arb.foreign_models(None)) == [h.LIVE, "other:latest"] and len(admin.calls) == 3
    run(arb.make_room())                                                # callable again mid-stage
    assert admin.loaded == [h.EMB] and admin.calls[3:] == [("unload", "other:latest"), ("unload", h.LIVE)]


def test_make_room_refuses_while_a_live_lease_is_held(h):
    # Global Constraints: never while any live lease is held. It unloads nothing, the live model
    # stays loaded, and the stage can tell the refusal from a failure
    for holder in ("human", "offline_raid", "voice", "preview"):
        admin = FakeAdmin([h.LIVE, h.REFL, h.EMB]); arb = GpuArbiter(admin, h.settings)
        arb.hold(holder)
        with pytest.raises(gpu.LiveLeaseHeld, match=holder) as e:
            run(arb.make_room())
        assert e.value.holders == {holder} and isinstance(e.value, RuntimeError)
        assert admin.calls == [] and admin.loaded == [h.LIVE, h.REFL, h.EMB]


def test_a_lease_taken_while_make_room_works_stops_it_before_the_live_model(h):
    async def waiting():                            # his login while it waits for the lock
        admin = FakeAdmin([h.LIVE, h.REFL, h.EMB]); arb = GpuArbiter(admin, h.settings)
        async with arb._lock:
            task = asyncio.create_task(arb.make_room())
            await asyncio.sleep(0)
            arb.hold("human")
        with pytest.raises(gpu.LiveLeaseHeld):
            await task
        assert admin.calls == []
    run(waiting())

    async def probing():                            # ... while it asks what is loaded
        started, finish = asyncio.Event(), asyncio.Event()
        class SlowAdmin(FakeAdmin):
            async def loaded_models(self):
                started.set()
                await finish.wait()
                return await super().loaded_models()
        admin = SlowAdmin([h.LIVE, h.REFL, h.EMB]); arb = GpuArbiter(admin, h.settings)
        task = asyncio.create_task(arb.make_room())
        await started.wait()
        arb.hold("offline_raid")
        finish.set()
        with pytest.raises(gpu.LiveLeaseHeld):
            await task
        assert admin.calls == []
    run(probing())

    class LoginAdmin(FakeAdmin):                    # ... between two unloads
        async def unload(self, model):
            await super().unload(model)
            arb.hold("human")
    admin = LoginAdmin([h.LIVE, h.REFL, "other:latest", h.EMB]); arb = GpuArbiter(admin, h.settings)
    with pytest.raises(gpu.LiveLeaseHeld):
        run(arb.make_room())
    assert admin.calls == [("unload", h.REFL)] and admin.loaded == [h.LIVE, "other:latest", h.EMB]


def test_make_room_clears_retired_models_and_prunes_them(h):
    admin = FakeAdmin([h.LIVE, h.REFL, h.EMB])
    arb = GpuArbiter(admin, h.settings)
    arb.reconfigure(replace(h.settings, live_model="next-live", reflection_model="next-reflection"))
    run(arb.make_room())
    assert admin.loaded == [h.EMB]
    assert set(arb._managed) == {"next-live:latest", "next-reflection:latest"}


def test_make_room_fails_when_the_models_are_reconfigured_meanwhile(h):
    async def probing():                            # a reload while it asks what is loaded
        started, finish = asyncio.Event(), asyncio.Event()
        class SlowAdmin(FakeAdmin):
            slow = True
            async def loaded_models(self):
                if self.slow:
                    started.set()
                    await finish.wait()
                return await super().loaded_models()
        admin = SlowAdmin([h.LIVE, h.REFL, h.EMB, "other:latest"])
        arb = GpuArbiter(admin, h.settings)
        task = asyncio.create_task(arb.make_room())
        await started.wait()
        arb.reconfigure(replace(h.settings, live_model="next-live"))
        finish.set()
        with pytest.raises(RuntimeError, match="nightly models changed during model admission"):
            await task
        assert admin.calls == []                    # nothing unloaded for the stale context
        admin.slow = False
        await arb.make_room()                       # the next call works on the new names
        assert admin.loaded == [h.EMB]
    run(probing())

    async def queued():                             # a reload while it waits for the lock
        admin = FakeAdmin([h.LIVE, h.EMB]); arb = GpuArbiter(admin, h.settings)
        async with arb._lock:                       # a hand-over holds the GPU work
            task = asyncio.create_task(arb.make_room())
            await asyncio.sleep(0)
            arb.reconfigure(replace(h.settings, reflection_model="next-reflection"))
        with pytest.raises(RuntimeError, match="models changed"):
            await task
        assert admin.calls == []
    run(queued())

    class ReloadingAdmin(FakeAdmin):                # a reload between two unloads
        async def unload(self, model):
            await super().unload(model)
            if len(self.calls) == 1:
                arb.reconfigure(replace(h.settings, reflection_model="next-reflection"))
    admin = ReloadingAdmin([h.LIVE, h.REFL, h.EMB]); arb = GpuArbiter(admin, h.settings)
    with pytest.raises(RuntimeError, match="models changed"):
        run(arb.make_room())
    assert admin.calls == [("unload", h.REFL)] and norm(h.REFL) in arb._managed     # stopped, kept ours
    run(arb.make_room())
    assert admin.loaded == [h.EMB]
    assert set(arb._managed) == {norm(h.LIVE), "next-reflection:latest"}           # pruned once confirmed


# -- after an image stage: a live model that loaded beside the worker is split -----------------

def test_after_make_room_the_hand_over_reloads_the_live_model_whole_once(h):
    # Final review C1: with the worker's ~10.5 GiB held, a mod-ollama-chat request loads Orion
    # into what is left, part of it on the CPU, and Ollama reuses that runner for a preload at
    # the same num_ctx. So once the GPU was shared, the hand-over unloads the live model first
    admin = FakeAdmin([h.LIVE, h.EMB]); arb = GpuArbiter(admin, h.settings)
    async def go():
        await arb.make_room()
        admin.loaded.append(h.LIVE)                 # loaded beside the worker
        await arb.acquire_live("human")
        assert admin.calls == [("unload", h.LIVE), ("unload", h.LIVE), ("preload", h.LIVE, -1)]
        await arb.release_live("human"); await arb.settled()
        del admin.calls[:]
        await arb.acquire_live("human")             # a relog: the whole model is kept
        assert admin.calls == [("preload", h.LIVE, -1)]
    run(go())


def test_a_hand_over_with_no_image_stage_before_it_keeps_the_live_model(h):
    admin = FakeAdmin([h.LIVE, h.REFL, h.EMB]); arb = GpuArbiter(admin, h.settings)
    run(arb.acquire_live("human"))
    assert admin.calls == [("unload", h.REFL), ("preload", h.LIVE, -1)]


def test_the_live_model_unloaded_by_ensure_model_is_whole_again_and_kept(h):
    admin = FakeAdmin([h.EMB]); arb = GpuArbiter(admin, h.settings)
    async def go():
        await arb.make_room()
        admin.loaded.append(h.LIVE)                 # beside the worker
        await arb.ensure_model(h.LIVE)              # a live stage keeps it: still split
        admin.loaded.append(h.REFL)
        await arb.acquire_live("human")
        assert admin.calls == [("unload", h.LIVE), ("unload", h.REFL), ("preload", h.LIVE, -1)]
        await arb.release_live("human"); await arb.settled()
        await arb.make_room()
        admin.loaded.append(h.LIVE)
        await arb.ensure_model(h.REFL)              # the next reflection stage unloads it ...
        admin.loaded += [h.REFL, h.LIVE]            # ... and it loads whole, as the 27B does
        del admin.calls[:]
        await arb.acquire_live("human")
        assert admin.calls == [("unload", h.REFL), ("preload", h.LIVE, -1)]
    run(go())


def test_a_make_room_refused_by_a_lease_does_not_mark_the_gpu_shared(h):
    admin = FakeAdmin([h.LIVE, h.EMB]); arb = GpuArbiter(admin, h.settings)
    async def go():
        arb.hold("voice")
        with pytest.raises(gpu.LiveLeaseHeld):
            await arb.make_room()
        await arb.hand_over()
        assert admin.calls == [("preload", h.LIVE, -1)]
    run(go())


def test_null_admin_loads_nothing_and_does_nothing(h):
    admin = NullAdmin(); arb = GpuArbiter(admin, h.settings)
    async def go():
        assert await admin.loaded_models() == []
        assert await admin.unload("m") is None and await admin.preload("m", -1) is None
        assert await admin.preload("m", -1, options={"num_ctx": 4096}) is None
        await arb.acquire_live("human"); await arb.ensure_model(h.REFL)
        assert await arb.foreign_models(h.REFL) == [] and arb.holders == {"human"}
    run(go())
    assert arb.admin is admin and type(arb.admin).__name__ == "NullAdmin"


# -- leave: a clean stop gives the chat model's room back ------------------------------------------

def left(caplog) -> list[str]:
    """The lines leave() logged."""
    return [r.getMessage() for r in caplog.records if r.getMessage().startswith("mind_model_")]


def leave(arb, caplog, *held) -> list[str]:
    with caplog.at_level(logging.INFO, logger="leeroy_mind"):
        run(arb.leave(frozenset(held)))
    return left(caplog)


def test_a_clean_stop_unloads_the_live_model_and_no_other(h, caplog):
    admin = FakeAdmin([h.EMB, h.REFL, "someone/else:7b", h.LIVE]); arb = GpuArbiter(admin, h.settings)
    assert leave(arb, caplog) == [f"mind_model_unloaded: model={h.LIVE}"]
    assert admin.calls == [("unload", h.LIVE)] and admin.loaded == [h.EMB, h.REFL, "someone/else:7b"]


def test_a_clean_stop_unloads_the_live_model_under_the_name_ollama_lists(h, caplog):
    admin = FakeAdmin(["solo:latest"]); arb = GpuArbiter(admin, replace(h.settings, live_model="solo"))
    assert leave(arb, caplog) == ["mind_model_unloaded: model=solo"]
    assert admin.calls == [("unload", "solo:latest")]


def test_a_clean_stop_asks_nothing_of_a_model_that_is_not_loaded(h, caplog):
    admin = FakeAdmin([h.EMB]); arb = GpuArbiter(admin, h.settings)
    assert leave(arb, caplog) == [f"mind_model_kept: model={h.LIVE} reason=not_loaded"]
    assert admin.calls == []            # a request for it could load it


@pytest.mark.parametrize("holder, reason", [
    ("voice_gpu", "voice_gpu"), ("discord", "discord"), ("offline_raid", "offline_raid"),
    ("human", "human"), ("tuning_preview", "tuning_preview"), ("selfie_request:4711", "selfie_request")])
@pytest.mark.parametrize("still", [False, True])
def test_a_clean_stop_leaves_the_model_to_any_other_holder(h, caplog, holder, reason, still):
    """`still`: the lease stands to the end. Otherwise it stood when the stop began and this mind's
    own shutdown dropped it: the voice worker, for one, keeps its VRAM past that."""
    admin = FakeAdmin([h.LIVE, h.EMB]); arb = GpuArbiter(admin, h.settings)
    if still:
        arb.hold(holder)
    assert leave(arb, caplog, *(() if still else (holder,))) == [
        f"mind_model_kept: model={h.LIVE} reason={reason}"]     # a code, never an id
    assert admin.calls == [] and h.LIVE in admin.loaded


def test_the_mind_s_own_server_lease_does_not_keep_the_model(h, caplog):
    admin = FakeAdmin([h.LIVE, h.EMB]); arb = GpuArbiter(admin, h.settings)
    assert leave(arb, caplog, "server") == [f"mind_model_unloaded: model={h.LIVE}"]
    assert admin.calls == [("unload", h.LIVE)]


def test_a_clean_stop_leaves_a_paused_gpu_and_a_gpu_run_alone(h, caplog):
    admin = FakeAdmin([h.LIVE, h.EMB]); arb = GpuArbiter(admin, h.settings)
    arb.paused = True
    assert leave(arb, caplog) == [f"mind_model_kept: model={h.LIVE} reason=gpu_paused"]
    arb.run_hold = "gpu_run_cli"
    caplog.clear()
    assert leave(arb, caplog) == [f"mind_model_kept: model={h.LIVE} reason=gpu_run"]
    assert admin.calls == []


def test_a_clean_stop_never_unloads_the_embedding_model(h, caplog):
    admin = FakeAdmin([h.EMB]); arb = GpuArbiter(admin, replace(h.settings, live_model=h.EMB))
    assert leave(arb, caplog) == [f"mind_model_kept: model={h.EMB} reason=embedding"]
    assert admin.calls == []


def test_the_unload_comes_after_a_let_go_in_flight(h, caplog):
    """The let-go is a request with a keep_alive: behind the unload it would load the model again."""
    admin = FakeAdmin([h.LIVE, h.EMB]); arb = GpuArbiter(admin, h.settings)
    async def go():
        arb.hold("server")
        await arb.release_live("server")
        await arb.leave(frozenset({"server"}))
    run(go())
    assert admin.calls == [("preload", h.LIVE, "10m"), ("unload", h.LIVE)] and admin.loaded == [h.EMB]


def test_an_ollama_that_does_not_answer_is_one_line(h, caplog):
    assert leave(GpuArbiter(DownAdmin([h.LIVE]), h.settings), caplog) == [
        f"mind_model_kept: model={h.LIVE} reason=ollama_failed"]
    caplog.clear()
    admin = FlakyAdmin([h.LIVE]); admin.down = True
    assert leave(GpuArbiter(admin, h.settings), caplog) == [
        f"mind_model_kept: model={h.LIVE} reason=ollama_failed"]
    assert "Traceback" not in caplog.text


@pytest.mark.parametrize("where", ["ollama", "lock"])
def test_a_hung_ollama_or_lock_ends_the_wait_in_time(h, caplog, monkeypatch, where):
    monkeypatch.setattr(gpu, "LEAVE_S", 0.05)

    class Hung(FakeAdmin):
        async def loaded_models(self):
            await asyncio.Event().wait()
    admin = Hung([h.LIVE]) if where == "ollama" else FakeAdmin([h.LIVE])
    arb = GpuArbiter(admin, h.settings)
    async def go():
        if where == "lock":
            await arb._lock.acquire()
        await asyncio.wait_for(arb.leave(), 5)
    with caplog.at_level(logging.INFO, logger="leeroy_mind"):
        run(go())
    assert left(caplog) == [f"mind_model_kept: model={h.LIVE} reason=timeout"] and admin.calls == []


def test_the_stop_s_requests_have_a_short_timeout_of_their_own(h, monkeypatch):
    """The process waits for the thread of a request that is still out, so ending the wait is not
    enough: the socket itself must give up."""
    sent = capture_urlopen(monkeypatch, ps={"models": [{"name": h.LIVE}, {"name": h.EMB}]})
    admin = HttpOllamaAdmin("http://localhost:11434"); arb = GpuArbiter(admin, h.settings)
    run(arb.leave())
    assert sent == [("/api/ps", None), ("/api/generate", {"model": h.LIVE, "keep_alive": 0})]
    assert sent.timeouts == [gpu.LEAVE_SOCKET_S] * 2 and gpu.LEAVE_SOCKET_S <= 5 and gpu.LEAVE_S <= 10
    run(admin.loaded_models())
    assert sent.timeouts[-1] == 30.0    # the admin itself keeps its own


# -- leave, while the model is still loading -------------------------------------------------------

class Loading:
    """Ollama over the fake network while it loads the live model: /api/ps lists a model only once it
    is loaded, and the request that loads it is answered only then (`land`, or `fail`)."""

    def __init__(self, h, monkeypatch):
        self.h, self.listed = h, [h.EMB]
        self.started, self.go, self.fails = threading.Event(), threading.Event(), False
        self.ps_takes, self.keeps = 0.0, {}         # how long each model stays once it has landed
        self.busy, self.refuses = set(), set()      # an unload ends only later; a request fails
        self.lands_during = None        # the load ends while Ollama answers the let-go: its "list" or "request"
        self.sent = capture_urlopen(monkeypatch, answer=self._answer)
        self.admin = HttpOllamaAdmin("http://localhost:11434")
        self.admin.gpu_gate = PauseGate()
        self.arb = GpuArbiter(self.admin, h.settings)

    def _answer(self, path, body):
        if path.endswith("/api/ps"):
            time.sleep(self.ps_takes if self.go.is_set() else 0)
            answer = json.dumps({"models": [{"name": n} for n in self.listed]}).encode()
            self._meanwhile("list")
            return answer
        if body["model"] in self.refuses:
            raise urllib.error.URLError("refused")
        if body["keep_alive"] == 0:
            if body["model"] not in self.busy:
                self.listed.remove(body["model"])
        else:
            if body["model"] not in self.listed:
                self.started.set()
                assert self.go.wait(5)
                if self.fails:
                    raise urllib.error.URLError("the runner ended")
                self.listed.append(body["model"])
            self.keeps[body["model"]] = body["keep_alive"]
            if body["keep_alive"] != -1:
                self._meanwhile("request")
        return b'{"done": true}'

    def _meanwhile(self, answering) -> None:
        if answering == self.lands_during and self.started.is_set():
            self.go.set()
            until = time.monotonic() + 5
            while self.admin.gpu_gate.lingering and time.monotonic() < until:
                time.sleep(0.001)

    async def stopped_while_loading(self, *, holder="server", held=False) -> None:
        """A lease (`held`: it stands already) starts the load, and the mind's shutdown cancels the
        hand-over and drops the lease."""
        assert held or self.arb.hold(holder)
        task = asyncio.create_task(self.arb.hand_over())
        while not self.started.is_set():
            await asyncio.sleep(0.001)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        await self.arb.release_live(holder)

    def asked(self) -> list[str]:
        """What was asked of Ollama, the load itself aside: "ps", or the model of an unload."""
        return ["ps" if body is None else body["model"] for _, body in self.sent
                if body is None or body["keep_alive"] == 0]


@pytest.fixture
def loading(h, monkeypatch):
    out = Loading(h, monkeypatch)
    yield out
    out.go.set()        # a red test must not leave the thread waiting


def leave_after(loading, caplog, *held, land=None, began=None, landed=False) -> float:
    """leave() once the stop has cancelled the load; `land`: the load ends that many seconds later,
    `landed`: it ended in the meantime. The seconds it took."""
    async def go():
        await loading.stopped_while_loading(holder=held[0] if held else "server")
        await loading.arb.settled()
        if landed:
            loading.go.set()
            await loading.admin.gpu_gate.landed()
            await asyncio.sleep(0)
        loop = asyncio.get_running_loop()
        if land is not None:
            loop.call_later(land, loading.go.set)
        start = loop.time()
        stop_began = () if began is None else (start - began,)
        await asyncio.wait_for(loading.arb.leave(frozenset(held or ("server",)), *stop_began), 4)
        took = loop.time() - start
        loading.go.set()
        return took
    with caplog.at_level(logging.INFO, logger="leeroy_mind"):
        return run(go())


def test_a_clean_stop_waits_for_a_load_under_way_and_then_unloads(h, loading, caplog, monkeypatch):
    """The load outlives its caller and pins the model as it lands. It may take longer than LEAVE_S,
    which then still stands for the two requests after it."""
    monkeypatch.setattr(gpu, "LEAVE_S", 0.4)
    assert leave_after(loading, caplog, land=0.6) >= 0.5
    assert left(caplog) == [f"mind_model_unloaded: model={h.LIVE}"]
    assert loading.listed == [h.EMB] and loading.asked()[-2:] == ["ps", h.LIVE]


def test_a_load_that_lands_late_still_leaves_time_for_the_unload(h, loading, caplog, monkeypatch):
    monkeypatch.setattr(gpu, "LOAD_UNTIL_S", 1.0)
    loading.ps_takes = 0.7
    assert leave_after(loading, caplog, land=0.5) > 1.0
    assert left(caplog) == [f"mind_model_unloaded: model={h.LIVE}"]


def test_an_ollama_that_hangs_after_the_load_is_a_timeout_and_no_longer_loading(h, loading, caplog, monkeypatch):
    monkeypatch.setattr(gpu, "LEAVE_S", 0.3)
    loading.ps_takes = 0.9
    leave_after(loading, caplog, land=0.1)
    assert left(caplog) == [f"mind_model_kept: model={h.LIVE} reason=timeout"]


@pytest.mark.parametrize("fails", [False, True])
def test_a_load_that_takes_too_long_is_named_and_still_waited_for(h, loading, caplog, monkeypatch, fails):
    """The process cannot end before that request does, so giving up would only leave the model. The
    first line is for a stop that is ended by force meanwhile, the second says what became of it."""
    monkeypatch.setattr(gpu, "LOAD_UNTIL_S", 0.1)
    loading.fails = fails
    assert leave_after(loading, caplog, land=0.4) >= 0.3
    assert left(caplog) == [f"mind_model_kept: model={h.LIVE} reason=still_loading",
                            f"mind_model_kept: model={h.LIVE} reason=not_loaded" if fails
                            else f"mind_model_unloaded: model={h.LIVE}"]
    assert loading.listed == [h.EMB]


def test_a_load_is_named_by_the_time_since_the_stop_began(h, loading, caplog):
    """A shutdown that has spent the time itself: the force is near, so the line comes at once."""
    leave_after(loading, caplog, began=gpu.LOAD_UNTIL_S + 1, land=0.2)
    assert left(caplog) == [f"mind_model_kept: model={h.LIVE} reason=still_loading",
                            f"mind_model_unloaded: model={h.LIVE}"]


def test_a_load_that_fails_leaves_nothing_to_unload(h, loading, caplog):
    loading.fails = True
    leave_after(loading, caplog, land=0.05)
    assert left(caplog) == [f"mind_model_kept: model={h.LIVE} reason=not_loaded"]
    assert h.LIVE not in loading.asked()


@pytest.mark.parametrize("holder", ["voice_gpu", "human"])
@pytest.mark.parametrize("landed", [False, True])
def test_a_load_that_lands_for_another_holder_does_not_stay_for_ever(h, loading, caplog, holder, landed):
    """The let-go of its lease found no model yet, so the load kept its pin. `landed`: it ended
    after that let-go and before the last step."""
    leave_after(loading, caplog, holder, land=None if landed else 0.2, landed=landed)
    assert left(caplog) == [f"mind_model_kept: model={h.LIVE} reason={holder}"]
    assert loading.listed == [h.EMB, h.LIVE] and loading.keeps[h.LIVE] == "10m" and h.LIVE not in loading.asked()
    assert loading.sent[-1][1]["options"] == {"num_ctx": LIVE_PRESET.options["num_ctx"]}   # no reload
    assert loading.sent.timeouts[-2:] == [gpu.LEAVE_SOCKET_S] * 2


def test_a_slow_load_for_another_holder_says_both_and_is_still_waited_for(h, loading, caplog, monkeypatch):
    monkeypatch.setattr(gpu, "LOAD_UNTIL_S", 0.1)
    leave_after(loading, caplog, "voice_gpu", land=0.4)
    assert left(caplog) == [f"mind_model_kept: model={h.LIVE} reason=voice_gpu,still_loading",
                            f"mind_model_kept: model={h.LIVE} reason=voice_gpu"]
    assert loading.keeps[h.LIVE] == "10m"


def test_a_pin_that_could_not_be_shortened_is_said(h, caplog):
    arb = GpuArbiter(DownAdmin([h.LIVE]), h.settings)
    async def go():
        arb.hold("voice_gpu")
        await arb.release_live("voice_gpu")
        await arb.leave(frozenset({"voice_gpu"}))
    with caplog.at_level(logging.INFO, logger="leeroy_mind"):
        run(go())
    assert left(caplog) == [f"mind_model_kept: model={h.LIVE} reason=voice_gpu,ollama_failed"]


def test_a_lease_that_still_stands_is_not_waited_for(h, loading, caplog):
    async def go():
        await loading.stopped_while_loading(holder="voice_gpu")
        loading.arb.hold("offline_raid")
        await asyncio.wait_for(loading.arb.leave(frozenset({"offline_raid"})), 2)
        loading.go.set()
    with caplog.at_level(logging.INFO, logger="leeroy_mind"):
        run(go())
    assert left(caplog) == [f"mind_model_kept: model={h.LIVE} reason=offline_raid,still_loading"]


@pytest.mark.parametrize("when", ["loaded", "loading"])
@pytest.mark.parametrize("holder", ["server", "voice_gpu"])
def test_a_live_model_changed_in_the_settings_does_not_keep_its_pin(h, loading, caplog, when, holder):
    """The reload names another model and no hand-over ran since, so the old one is what is pinned."""
    async def go():
        new = replace(h.settings, live_model="new-live:latest")
        if when == "loaded":
            loading.go.set()
            await loading.arb.acquire_live(holder)
            loading.arb.reconfigure(new)
            await loading.arb.release_live(holder)
        else:
            await loading.stopped_while_loading(holder=holder)
            loading.arb.reconfigure(new)
            asyncio.get_running_loop().call_later(0.2, loading.go.set)
        await loading.arb.settled()
        await loading.arb.leave(frozenset({holder}))
    with caplog.at_level(logging.INFO, logger="leeroy_mind"):
        run(go())
    if holder == "server":
        assert left(caplog) == [f"mind_model_unloaded: model={h.LIVE}"] and loading.listed == [h.EMB]
    else:
        assert left(caplog) == [f"mind_model_kept: model={h.LIVE} reason=voice_gpu"]
        assert loading.listed == [h.EMB, h.LIVE] and loading.keeps[h.LIVE] == "10m"


@pytest.mark.parametrize("night", [False, True])
def test_a_retired_live_model_that_a_hand_over_unloaded_is_forgotten(h, loading, caplog, night):
    """Loaded again later by somebody else, or as the night's model, it is no model of the stop's."""
    async def go():
        loading.go.set()
        await loading.arb.acquire_live("server")
        loading.arb.reconfigure(replace(h.settings, live_model="new-live:latest",
                                        reflection_model=h.LIVE if night else h.settings.reflection_model))
        await loading.arb.hand_over()
        assert loading.listed == [h.EMB, "new-live:latest"]
        loading.listed.append(h.LIVE)
        await loading.arb.release_live("server")
        await loading.arb.leave(frozenset({"server"}))
    with caplog.at_level(logging.INFO, logger="leeroy_mind"):
        run(go())
    assert left(caplog) == ["mind_model_unloaded: model=new-live:latest"] and loading.listed == [h.EMB, h.LIVE]


def test_a_retired_live_model_that_is_the_embedding_model_is_left_alone(h, loading, caplog):
    loading.arb = GpuArbiter(loading.admin, replace(h.settings, live_model=h.EMB))
    loading.arb.reconfigure(h.settings)
    with caplog.at_level(logging.INFO, logger="leeroy_mind"):
        run(loading.arb.leave(frozenset({"server"})))
    assert left(caplog) == [f"mind_model_kept: model={h.LIVE} reason=not_loaded"] and loading.asked() == ["ps"]


def test_a_stop_after_a_night_still_knows_the_live_model(h, loading, caplog):
    """The night's model swap sees the live model gone; the next login loads it again."""
    async def go():
        loading.go.set()
        await loading.arb.ensure_model(h.settings.reflection_model)
        await loading.arb.acquire_live("server")
        await loading.arb.release_live("server")
        await loading.arb.leave(frozenset({"server"}))
    with caplog.at_level(logging.INFO, logger="leeroy_mind"):
        run(go())
    assert left(caplog) == [f"mind_model_unloaded: model={h.LIVE}"] and loading.listed == [h.EMB]


def test_an_ollama_that_hangs_after_another_holders_load_says_both(h, loading, caplog, monkeypatch):
    monkeypatch.setattr(gpu, "LEAVE_S", 0.3)
    loading.ps_takes = 1.0
    leave_after(loading, caplog, "voice_gpu", land=0.1)
    assert left(caplog) == [f"mind_model_kept: model={h.LIVE} reason=voice_gpu,timeout"]


@pytest.mark.parametrize("server", [True, False])
def test_a_photo_under_way_as_the_stop_begins_leaves_the_model_ten_minutes(h, loading, caplog, server):
    """The photo's end loads the live model again. It closes after the server's lease, as in the real stop."""
    loading.arb.live_admission = BorrowGate(h.clock)

    async def go():
        loading.go.set()
        if server:
            await loading.arb.acquire_live("server")
        else:
            loading.listed.append(h.LIVE)
        begun = asyncio.Event()

        async def photo():
            async with loading.arb.borrow("selfie_request:1"):
                begun.set()
                await asyncio.sleep(9)
        task = asyncio.create_task(photo())
        await begun.wait()
        held = loading.arb.holders
        await loading.arb.release_live("server")
        await loading.arb.settled()
        await loading.arb.close_borrow()
        await asyncio.gather(task, return_exceptions=True)
        await loading.arb.leave(held)
    with caplog.at_level(logging.INFO, logger="leeroy_mind"):
        run(go())
    assert left(caplog) == [f"mind_model_kept: model={h.LIVE} reason=selfie_request"]
    assert loading.listed == [h.EMB, h.LIVE] and loading.keeps == {h.LIVE: "10m"}


def test_a_photo_that_ends_with_no_other_lease_leaves_no_pin(h, loading):
    loading.arb.live_admission = BorrowGate(h.clock)

    async def go():
        loading.go.set()
        async with loading.arb.borrow("selfie_request:1"):
            pass
        await loading.arb.settled()
    run(go())
    assert loading.keeps == {h.LIVE: "10m"}


def test_a_photo_stopped_while_it_makes_way_leaves_the_model_ten_minutes(h, loading, caplog):
    """A priority photo reserves its lease while background work ends: the server's lease is not the last then."""
    begun = asyncio.Event()

    async def preempt():
        begun.set()
        await asyncio.sleep(9)
    loading.arb.live_admission = BorrowGate(h.clock)
    loading.arb.borrow_busy = lambda: True

    async def go():
        loading.go.set()
        await loading.arb.acquire_live("server")
        loading.arb._preempt = preempt

        async def photo():
            async with loading.arb.borrow("selfie_request:1", priority=True):
                pytest.fail("the background work has not ended")
        task = asyncio.create_task(photo())
        await begun.wait()
        held = loading.arb.holders
        await loading.arb.release_live("server")
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        await loading.arb.leave(held)
    with caplog.at_level(logging.INFO, logger="leeroy_mind"):
        run(go())
    assert left(caplog) == [f"mind_model_kept: model={h.LIVE} reason=selfie_request"]
    assert loading.keeps == {h.LIVE: "10m"}


def two_models(h, loading, *held, refuses=None) -> None:
    """leave() with a retired live model and the new one both loaded."""
    async def go():
        loading.go.set()
        await loading.arb.acquire_live(held[0])
        loading.arb.reconfigure(replace(h.settings, live_model="new-live:latest"))
        loading.listed.append("new-live:latest")
        await loading.arb.release_live(held[0])
        await loading.arb.settled()
        if refuses:
            loading.refuses.add(refuses)
        await loading.arb.leave(frozenset(held))
    run(go())


def test_a_stop_unloads_both_of_two_live_models(h, loading, caplog):
    with caplog.at_level(logging.INFO, logger="leeroy_mind"):
        two_models(h, loading, "server")
    assert left(caplog) == [f"mind_model_unloaded: model={h.LIVE}", "mind_model_unloaded: model=new-live:latest"]
    assert loading.listed == [h.EMB]


def test_each_of_two_live_models_has_its_own_outcome(h, loading, caplog):
    with caplog.at_level(logging.INFO, logger="leeroy_mind"):
        two_models(h, loading, "server", refuses="new-live:latest")
    assert left(caplog) == [f"mind_model_unloaded: model={h.LIVE}",
                            "mind_model_kept: model=new-live:latest reason=ollama_failed"]


def test_another_holder_s_two_live_models_both_lose_their_pin(h, loading, caplog):
    with caplog.at_level(logging.INFO, logger="leeroy_mind"):
        two_models(h, loading, "voice_gpu")
    assert left(caplog) == [f"mind_model_kept: model={m} reason=voice_gpu" for m in (h.LIVE, "new-live:latest")]
    assert loading.keeps == {h.LIVE: "10m", "new-live:latest": "10m"}


async def new_one_loads_beside_the_old_one(h, loading) -> None:
    """A chat still runs on the old one, so it is listed on, and the let-go finds it while the new one loads."""
    loading.go.set()
    await loading.arb.acquire_live("voice_gpu")
    loading.busy.add(h.LIVE)
    loading.arb.reconfigure(replace(h.settings, live_model="new-live:latest"))
    loading.go.clear()
    loading.started.clear()
    await loading.stopped_while_loading(holder="voice_gpu", held=True)


@pytest.mark.parametrize("stop", [False, True])
@pytest.mark.parametrize("during", ["list", "request"])
def test_a_load_that_lands_while_the_let_go_asks_does_not_keep_its_pin(h, loading, caplog, during, stop):
    """The list the let-go works from was taken before it, and by the end nothing is under way any more."""
    loading.lands_during = during

    async def go():
        await new_one_loads_beside_the_old_one(h, loading)
        await (loading.arb.leave(frozenset({"voice_gpu"})) if stop else loading.arb.settled())
    with caplog.at_level(logging.INFO, logger="leeroy_mind"):
        run(go())
    assert loading.keeps == {h.LIVE: "10m", "new-live:latest": "10m"}
    assert [b["model"] for _, b in loading.sent if b and b["keep_alive"] == "10m"] == [h.LIVE, "new-live:latest"]
    assert left(caplog) == [f"mind_model_kept: model={m} reason=voice_gpu" for m in (h.LIVE, "new-live:latest")
                            if stop]


@pytest.mark.parametrize("landed", [False, True])
def test_a_new_live_model_that_lands_beside_the_old_one_does_not_keep_its_pin(h, loading, caplog, landed):
    async def go():
        await new_one_loads_beside_the_old_one(h, loading)
        await loading.arb.settled()
        if landed:
            loading.go.set()
            await loading.admin.gpu_gate.landed()
            await asyncio.sleep(0)
        else:
            asyncio.get_running_loop().call_later(0.2, loading.go.set)
        await loading.arb.leave(frozenset({"voice_gpu"}))
    with caplog.at_level(logging.INFO, logger="leeroy_mind"):
        run(go())
    assert loading.keeps == {h.LIVE: "10m", "new-live:latest": "10m"}


def test_the_line_for_a_slow_load_names_the_model_that_loads(h, loading, caplog, monkeypatch):
    """The settings name another one since."""
    monkeypatch.setattr(gpu, "LOAD_UNTIL_S", 0.1)

    async def go():
        await loading.stopped_while_loading()
        loading.arb.reconfigure(replace(h.settings, live_model="new-live:latest"))
        asyncio.get_running_loop().call_later(0.3, loading.go.set)
        await loading.arb.leave(frozenset({"server"}))
    with caplog.at_level(logging.INFO, logger="leeroy_mind"):
        run(go())
    assert left(caplog) == [f"mind_model_kept: model={h.LIVE} reason=still_loading",
                            f"mind_model_unloaded: model={h.LIVE}"]


def test_a_holder_with_no_model_on_the_card_is_said_so(h, caplog):
    arb = GpuArbiter(FakeAdmin([h.EMB]), h.settings)
    assert leave(arb, caplog, "voice_gpu") == [f"mind_model_kept: model={h.LIVE} reason=voice_gpu,not_loaded"]


def test_a_let_go_that_hangs_still_names_the_holder(h, loading, caplog, monkeypatch):
    monkeypatch.setattr(gpu, "LEAVE_S", 0.3)

    async def go():
        loading.go.set()
        await loading.arb.acquire_live("human")
        loading.ps_takes = 1.0
        await loading.arb.release_live("human")
        await loading.arb.leave(frozenset({"human"}))
    with caplog.at_level(logging.INFO, logger="leeroy_mind"):
        run(go())
    assert left(caplog) == [f"mind_model_kept: model={h.LIVE} reason=human,timeout"]


def test_a_pin_that_was_shortened_already_is_not_touched_again(h, caplog):
    admin = FakeAdmin([h.EMB]); arb = GpuArbiter(admin, h.settings)
    async def go():
        await arb.acquire_live("voice_gpu")
        await arb.release_live("voice_gpu")
        await arb.settled()
    run(go())
    assert leave(arb, caplog, "voice_gpu") == [f"mind_model_kept: model={h.LIVE} reason=voice_gpu"]
    assert admin.calls == [("preload", h.LIVE, -1), ("preload", h.LIVE, "10m")]


def test_a_lease_taken_again_keeps_the_pin(h, loading, caplog):
    """The let-go found nothing, so it is due still; but the model has landed for a lease that stands."""
    async def go():
        await loading.stopped_while_loading(holder="voice_gpu")
        await loading.arb.settled()
        loading.arb.hold("voice_gpu")
        loading.go.set()
        await loading.admin.gpu_gate.landed()
        await loading.arb.leave(frozenset({"voice_gpu"}))
    with caplog.at_level(logging.INFO, logger="leeroy_mind"):
        run(go())
    assert left(caplog) == [f"mind_model_kept: model={h.LIVE} reason=voice_gpu"]
    assert loading.keeps == {h.LIVE: -1}


def test_a_let_go_that_finds_nothing_stays_due(h, loading):
    """The restore after a GPU run pins the model for a lease, without the arbiter's lock. Its caller waits
    for it, so it does not count as a load left behind."""
    async def go():
        loading.arb.hold("human")
        restore = asyncio.create_task(loading.admin.preload(h.LIVE, -1))
        while not loading.started.is_set():
            await asyncio.sleep(0.001)
        await loading.arb.release_live("human")
        await loading.arb.settled()
        loading.go.set()
        await restore
        await loading.arb.leave(frozenset({"human"}))
    run(go())
    assert loading.keeps == {h.LIVE: "10m"}


def test_a_release_runs_through_without_giving_up_control(h):
    """The end of a photo awaits it before it says that it is done: a cancellation in between would hang
    whoever waits for that."""
    arb = GpuArbiter(FakeAdmin([h.LIVE]), h.settings)
    async def go():
        arb.hold("voice_gpu")
        with pytest.raises(StopIteration):
            arb.release_live("voice_gpu").send(None)
        assert not arb.holders
        await arb.settled()
    run(go())
