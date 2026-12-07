import asyncio
import ctypes
import logging
import threading

import pytest

from leeroy_mind.gputrain import foreign as F
from leeroy_mind.gputrain.foreign import Detector, ProcUse, fold, parse_instance, util_of


class FakeSource:
    def __init__(self, samples):
        self.samples = list(samples)

    def sample(self):
        s = self.samples.pop(0) if len(self.samples) > 1 else self.samples[0]
        return {pid: ProcUse(pid, mb, util) for pid, (mb, util) in s.items()}


def detector(samples, own=(), images=None, used=None, baseline_mb=0, parents=None, baseline_pids=()):
    images = images or {}
    usedq = list(used) if used else None
    d = Detector(FakeSource(samples), own=lambda: frozenset(own),
                 names=lambda pids: {p: images[p] for p in pids if p in images},
                 parents=lambda: dict(parents or {}),
                 used=(lambda: usedq.pop(0) if len(usedq) > 1 else usedq[0]) if usedq else (lambda: None))
    d.baseline_mb = baseline_mb
    d.baseline_keys = frozenset((p, images.get(p)) for p in baseline_pids)
    return d


def test_parse_engine_and_memory_instances():
    assert parse_instance("pid_4321_luid_0x00000000_0x0000D1A5_phys_0_eng_3_engtype_3D") == (4321, "3D")
    assert parse_instance("pid_4321_luid_0x00000000_0x0000D1A5_phys_0") == (4321, None)
    assert parse_instance("_Total") is None


def test_compute_and_cuda_count_copy_does_not():
    assert util_of({"Compute_0": 20.0, "Copy": 90.0}) == 20.0 and util_of({"Copy": 90.0}) == 0.0
    assert util_of({"Cuda": 7.0, "VideoDecode": 80.0, "3D": 3.0}) == 7.0


def test_a_big_foreign_process_needs_two_samples():
    d = detector(samples=[{77: (6000, 9.0)}, {77: (6000, 9.0)}])
    assert d.observe() is None and d.observe().pids == (77,)


def test_a_blip_resets_the_streak():
    d = detector(samples=[{77: (6000, 9.0), 1: (1, 0.0)}, {1: (1, 0.0)}, {77: (6000, 9.0), 1: (1, 0.0)}])
    assert d.observe() is None and d.observe() is None and d.observe() is None


def test_own_tree_ollama_and_dwm_are_never_foreign():
    d = detector(samples=[{10: (16000, 99.0), 20: (19000, 80.0), 30: (300, 20.0)}] * 2, own={10},
                 images={20: "ollama_llama_server.exe", 30: "dwm.exe"})
    assert d.observe() is None and d.observe() is None


def test_wow_is_foreign_at_once_even_at_the_login_screen():
    assert detector(samples=[{55: (200, 2.0)}], images={55: "wow.exe"}).observe().pids == (55,)


def test_utilization_alone_counts_when_sustained():
    d = detector(samples=[{66: (0, 45.0)}, {66: (0, 45.0)}])
    d.observe()
    assert d.observe().pids == (66,)


def test_cross_check_catches_unattributed_vram():
    d = detector(samples=[{10: (6000, 50.0)}] * 2, own={10}, used=[6000 + 2500 + 1600] * 2, baseline_mb=2500)
    d.observe()
    f = d.observe()
    assert f.cross is True and f.pids == ()


def test_cross_check_quiet_within_margin():
    d = detector(samples=[{10: (6000, 50.0)}] * 2, own={10}, used=[6000 + 2500 + 1000] * 2, baseline_mb=2500)
    assert d.observe() is None and d.observe() is None


def test_findings_and_logs_carry_no_names(caplog):
    caplog.set_level(logging.DEBUG)
    d = detector(samples=[{55: (200, 2.0)}], images={55: "wow.exe"})
    f = d.observe()
    assert "wow" not in repr(f).lower() and "wow" not in caplog.text.lower()
    assert d.names_of(f) == ["wow.exe"]


def test_preflight_takes_six_samples_and_a_median_baseline():
    slept = []

    async def sleep(s):
        slept.append(s)

    d = detector(samples=[{10: (4000, 0.0), 20: (1000, 0.0)}], own={10}, images={20: "ollama.exe"},
                 used=[7000, 7100, 7000, 9000, 7000, 7100])
    f = asyncio.run(d.preflight(sleep))
    assert f is None and slept == [5.0] * 5
    assert d.baseline_mb == 2050


def test_the_system_pseudo_process_is_never_foreign():
    d = detector(samples=[{8: (34000, 0.3)}] * 2)
    assert d.observe() is None and d.observe() is None


def test_ollama_runner_tree_is_own_but_a_llama_server_of_his_is_not():
    images = {1: "ollama.exe", 2: "llama-server.exe", 3: "llama-server.exe"}
    samples = [{2: (18000, 9.0), 3: (9000, 9.0)}] * 2
    d = detector(samples=samples, images=images, parents={2: 1, 3: 999})
    assert d.observe() is None
    f = d.observe()
    assert f.pids == (3,)


def test_ollama_ancestry_is_bounded_and_survives_cycles():
    images = {1: "ollama.exe"}
    deep = {2: 3, 3: 4, 4: 5, 5: 6, 6: 1}
    d = detector(samples=[{2: (9000, 9.0)}] * 2, images=images, parents=deep)
    d.observe()
    assert d.observe().pids == (2,)
    d = detector(samples=[{2: (9000, 9.0)}] * 2, images=images, parents={2: 3, 3: 2})
    d.observe()
    assert d.observe().pids == (2,)


def test_proposed_idle_desktop_apps_are_not_foreign():
    idle = {1: (7000, 0.0), 2: (1200, 0.0), 3: (166, 24.0), 4: (64, 7.0)}
    d = detector(samples=[idle] * 3, baseline_pids=idle)
    assert [d.observe() for _ in range(3)] == [None] * 3


def test_proposed_active_game_or_render_is_foreign():
    d = detector(samples=[{9: (3000, 6.0)}] * 2)
    d.observe()
    assert d.observe().pids == (9,)


def test_proposed_idle_load_growth_is_caught_by_the_cross_check():
    d = detector(samples=[{9: (5000, 0.0)}] * 2, used=[2500 + 5000 + 100 + 1600] * 2, baseline_mb=2600, baseline_pids={9})
    d.observe()
    assert d.observe().cross is True


def test_a_new_pid_at_1_1_gb_and_3_percent_is_foreign():
    d = detector(samples=[{5: (1126, 3.0)}] * 2)
    d.observe()
    assert d.observe().pids == (5,)


def test_a_baseline_pid_at_1_1_gb_and_3_percent_is_not_foreign():
    d = detector(samples=[{5: (1126, 3.0)}] * 3, baseline_pids={5})
    assert [d.observe() for _ in range(3)] == [None] * 3


def test_a_baseline_browser_at_24_percent_is_not_foreign():
    d = detector(samples=[{6: (166, 24.0)}] * 3, baseline_pids={6})
    assert [d.observe() for _ in range(3)] == [None] * 3


def test_a_new_pid_at_20_percent_sustained_is_foreign():
    d = detector(samples=[{7: (100, 20.0)}] * 2, baseline_pids={6})
    assert d.observe() is None and d.observe().pids == (7,)


def test_wow_is_foreign_on_its_first_sample_even_as_a_baseline_pid():
    d = detector(samples=[{55: (200, 1.0)}], images={55: "wow.exe"}, baseline_pids={55})
    assert d.observe().pids == (55,)


def test_preflight_records_the_pids_present_at_the_baseline():
    async def sleep(s):
        pass

    d = detector(samples=[{1: (100, 0.0)}, {1: (100, 0.0), 2: (100, 0.0)}], used=[5000])
    asyncio.run(d.preflight(sleep))
    assert {p for p, _ in d.baseline_keys} == {1}  # only the first sample is the baseline


IDLE_DESKTOP = {1: (7000, 0.0), 2: (1200, 0.0), 3: (166, 24.0)}


def test_preflight_is_clear_on_his_idle_desktop():
    async def sleep(s):
        pass

    d = detector(samples=[IDLE_DESKTOP], used=[9000])
    assert asyncio.run(d.preflight(sleep)) is None
    assert d.baseline_mb == 9000 and not any(d._streak.values())


def test_preflight_still_flags_a_pid_that_first_appears_later():
    async def sleep(s):
        pass

    later = dict(IDLE_DESKTOP) | {9: (1126, 3.0)}
    d = detector(samples=[IDLE_DESKTOP, later, later, later, later, later], used=[9000])
    assert asyncio.run(d.preflight(sleep)).pids == (9,)


def test_pid_reuse_with_another_image_gets_the_strict_bar():
    d = detector(samples=[{5: (166, 24.0)}] * 2, images={5: "other.exe"})
    d.baseline_keys = frozenset({(5, "brave.exe")})
    assert d.observe() is None and d.observe().pids == (5,)


def test_unreadable_image_is_relaxed_only_if_unreadable_at_baseline_too():
    d = detector(samples=[{5: (166, 24.0)}] * 3, baseline_pids={5})  # (5, None) in the baseline
    assert [d.observe() for _ in range(3)] == [None] * 3
    d = detector(samples=[{5: (166, 24.0)}] * 2, images={5: "x.exe"})
    d.baseline_keys = frozenset({(5, None)})  # was unreadable then, readable now: a different process
    d.observe()
    assert d.observe().pids == (5,)


def test_preflight_counts_bad_rows_in_every_sample():
    """A partial sample anywhere in the preflight is seen, not only in the last one."""
    class Src(FakeSource):
        def __init__(self, samples, bad):
            super().__init__(samples)
            self.bad = list(bad)
            self.bad_rows = 0

        def sample(self):
            self.bad_rows = self.bad.pop(0)
            return super().sample()

    d = Detector(Src([{1: (10, 0.0)}], [0, 3, 0, 0, 0, 0]), own=lambda: frozenset(), names=lambda pids: {},
                 parents=lambda: {}, used=lambda: 100)
    asyncio.run(d.preflight(lambda s: asyncio.sleep(0)))
    assert d.preflight_bad_rows == 3 and d.source.bad_rows == 0
    d.source.bad = [0] * 6
    asyncio.run(d.preflight(lambda s: asyncio.sleep(0)))
    assert d.preflight_bad_rows == 0


def test_a_baseline_pid_vanishing_for_one_sample_stays_baseline():
    d = detector(samples=[{5: (166, 24.0), 1: (1, 0.0)}, {1: (1, 0.0)}, {5: (166, 24.0), 1: (1, 0.0)},
                          {5: (166, 24.0), 1: (1, 0.0)}], baseline_pids={5})
    assert [d.observe() for _ in range(4)] == [None] * 4


def test_an_empty_sample_is_a_failed_one_even_without_nvidia_smi():
    d = detector(samples=[{}], used=None)
    with pytest.raises(OSError):
        d.observe()
    with pytest.raises(OSError):
        asyncio.run(d.preflight(lambda s: asyncio.sleep(0)))


def _row(name, status=0, large=None, dbl=None):
    v = F._FmtValue(status)
    if large is not None:
        v.v.largeValue = large
    if dbl is not None:
        v.v.doubleValue = dbl
    return F._Item(name, v)


MEM = "pid_7_luid_0x00000000_0x0000D1A5_phys_0"
ENG = "pid_7_luid_0x00000000_0x0000D1A5_phys_0_eng_0_engtype_3D"


def test_fold_zero_rows_fails_and_all_bad_rows_fail():
    with pytest.raises(OSError):
        fold([], [])
    with pytest.raises(OSError):
        fold([_row(MEM, status=0xC0000BBA)], [_row(ENG, status=0xC0000BBA)])


def test_fold_counts_dropped_bad_rows_and_keeps_good_ones():
    out, bad = fold([_row(MEM, large=3 * 1024 * 1024)], [_row(ENG, dbl=30.0), _row(ENG, status=0xC0000BBA)])
    assert bad == 1 and out[7].dedicated_mb == 3 and out[7].util == 30.0


class FakePdh:
    """PdhGetFormattedCounterArrayW that reports MORE_DATA on the first data call, as when an instance appears."""

    def __init__(self, race):
        self.race, self.calls, self.keep = race, 0, []

    def PdhGetFormattedCounterArrayW(self, handle, fmt, size, count, buf):
        self.calls += 1
        sz, ct = size._obj, count._obj
        if buf is None:
            sz.value, ct.value = ctypes.sizeof(F._Item), 1
            return F._PDH_MORE_DATA - (1 << 32)
        if self.race and self.calls == 2:
            sz.value = 2 * ctypes.sizeof(F._Item)
            return F._PDH_MORE_DATA - (1 << 32)
        item = (F._Item * 1).from_buffer(buf)
        name = ctypes.create_unicode_buffer(MEM)
        self.keep.append(name)
        item[0].name = ctypes.cast(name, ctypes.c_wchar_p)  # the kept buffer itself: a str would be a temporary
        item[0].value.CStatus = 0
        ct.value = 1
        return 0


def test_more_data_race_is_retried_once_and_does_not_raise():
    src = F.PdhSource()
    src._pdh = FakePdh(race=True)
    assert len(src._items(None, F._PDH_FMT_LARGE)) == 1 and src._pdh.calls == 4


def test_more_data_twice_in_a_row_is_a_failed_sample():
    src = F.PdhSource()
    fake = FakePdh(race=True)
    orig = fake.PdhGetFormattedCounterArrayW
    fake.PdhGetFormattedCounterArrayW = lambda h, f, sz, ct, buf: (
        F._PDH_MORE_DATA - (1 << 32) if buf is not None else orig(h, f, sz, ct, buf))
    src._pdh = fake
    with pytest.raises(OSError):
        src._items(None, F._PDH_FMT_LARGE)


async def _no_sleep(s):
    pass


def test_preflight_without_any_vram_reading_refuses_and_never_reads_it_as_zero():
    """nvidia-smi fails through the preflight and recovers later: his idle 5000 MB must not turn into a cross
    finding, so the preflight refuses instead of keeping a zero baseline."""
    d = detector(samples=[{1: (5000, 0.0)}], used=[None] * 6 + [5000 + 200] * 3)
    d.baseline_mb = None
    with pytest.raises(OSError):
        asyncio.run(d.preflight(_no_sleep))
    assert d.baseline_mb is None
    with pytest.raises(OSError):
        d.observe()


def test_a_second_preflight_never_inherits_the_first_ones_baseline():
    readings = [9000] * 6 + [None] * 6
    d = Detector(FakeSource([IDLE_DESKTOP]), own=frozenset, names=lambda pids: {}, parents=lambda: {},
                 used=lambda: readings.pop(0))
    assert asyncio.run(d.preflight(_no_sleep)) is None and d.baseline_mb == 9000
    with pytest.raises(OSError):
        asyncio.run(d.preflight(_no_sleep))
    assert d.baseline_mb is None


def test_a_detector_without_a_baseline_refuses_to_observe():
    d = Detector(FakeSource([IDLE_DESKTOP]), own=frozenset, names=lambda pids: {}, parents=lambda: {},
                 used=lambda: 9000)
    assert d.baseline_mb is None
    with pytest.raises(OSError):
        d.observe()


def test_missing_readings_are_left_out_of_the_median_not_counted_as_zero():
    d = detector(samples=[{1: (100, 0.0)}], used=[None, 7000, None, 7100, None, 7000])
    asyncio.run(d.preflight(_no_sleep))
    assert d.baseline_mb == 7000


def test_preflight_samples_and_classifies_off_the_event_loop():
    """PdhSource.sample sleeps, used_mb runs nvidia-smi and the image/parent lookups call Windows: the loop must not
    wait on any of them."""
    seen = []

    def mark(value):
        seen.append(threading.get_ident())
        return value

    class Src(FakeSource):
        def sample(self):
            return mark(super().sample())

    async def body():
        d = Detector(Src([{1: (10, 0.0)}]), own=lambda: mark(frozenset()), names=lambda pids: mark({}),
                     parents=lambda: mark({}), used=lambda: mark(100))
        await d.preflight(lambda s: asyncio.sleep(0))
        return threading.get_ident()

    loop_thread = asyncio.run(body())
    assert len(seen) >= 6 * 4 and loop_thread not in seen


class FakeQueryPdh:
    """PdhOpenQueryW succeeds; PdhAddEnglishCounterW fails on the counter numbered `fail_at` (1 or 2)."""

    def __init__(self, fail_at):
        self.fail_at, self.adds, self.opened, self.closed = fail_at, 0, [], []

    def PdhOpenQueryW(self, source, user, query):
        self.adds = 0
        query._obj.value = 0x1000 + len(self.opened)
        self.opened.append(query._obj.value)
        return 0

    def PdhAddEnglishCounterW(self, query, path, user, counter):
        self.adds += 1
        if self.adds == self.fail_at:
            return 0xC0000BB8 - (1 << 32)
        counter._obj.value = 0x2000 + self.adds
        return 0

    def PdhCloseQuery(self, query):
        self.closed.append(query.value if isinstance(query, ctypes.c_void_p) else query)
        return 0


@pytest.mark.parametrize("fail_at", [1, 2])
def test_a_counter_that_cannot_be_added_closes_its_query(monkeypatch, fail_at):
    fake = FakeQueryPdh(fail_at)
    monkeypatch.setattr(F, "_load_pdh", lambda: fake)
    src = F.PdhSource()
    for _ in range(3):
        with pytest.raises(OSError):
            src.sample()
    assert len(fake.opened) == 3 and sorted(fake.closed) == sorted(fake.opened)
    src.close()
    assert len(fake.closed) == 3
