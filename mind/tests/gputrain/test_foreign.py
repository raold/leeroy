import asyncio
import logging

from leeroy_mind.gputrain.foreign import Detector, ProcUse, parse_instance, util_of


class FakeSource:
    def __init__(self, samples):
        self.samples = list(samples)

    def sample(self):
        s = self.samples.pop(0) if len(self.samples) > 1 else self.samples[0]
        return {pid: ProcUse(pid, mb, util) for pid, (mb, util) in s.items()}


def detector(samples, own=(), images=None, used=None, baseline_mb=0):
    images = images or {}
    usedq = list(used) if used else None
    d = Detector(FakeSource(samples), own=lambda: frozenset(own),
                 names=lambda pids: {p: images[p] for p in pids if p in images},
                 used=(lambda: usedq.pop(0) if len(usedq) > 1 else usedq[0]) if usedq else (lambda: None))
    d.baseline_mb = baseline_mb
    return d


def test_parse_engine_and_memory_instances():
    assert parse_instance("pid_4321_luid_0x00000000_0x0000D1A5_phys_0_eng_3_engtype_3D") == (4321, "3D")
    assert parse_instance("pid_4321_luid_0x00000000_0x0000D1A5_phys_0") == (4321, None)
    assert parse_instance("_Total") is None


def test_compute_and_cuda_count_copy_does_not():
    assert util_of({"Compute_0": 20.0, "Copy": 90.0}) == 20.0 and util_of({"Copy": 90.0}) == 0.0
    assert util_of({"Cuda": 7.0, "VideoDecode": 80.0, "3D": 3.0}) == 7.0


def test_a_big_foreign_process_needs_two_samples():
    d = detector(samples=[{77: (6000, 0.0)}, {77: (6000, 0.0)}])
    assert d.observe() is None and d.observe().pids == (77,)


def test_a_blip_resets_the_streak():
    d = detector(samples=[{77: (6000, 0.0)}, {}, {77: (6000, 0.0)}])
    assert d.observe() is None and d.observe() is None and d.observe() is None


def test_own_tree_ollama_and_dwm_are_never_foreign():
    d = detector(samples=[{10: (16000, 99.0), 20: (19000, 80.0), 30: (300, 20.0)}] * 2, own={10},
                 images={20: "ollama_llama_server.exe", 30: "dwm.exe"})
    assert d.observe() is None and d.observe() is None


def test_wow_is_foreign_at_once_even_at_the_login_screen():
    assert detector(samples=[{55: (200, 2.0)}], images={55: "wow.exe"}).observe().pids == (55,)


def test_utilization_alone_counts_when_sustained():
    d = detector(samples=[{66: (0, 20.0)}, {66: (0, 20.0)}])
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
