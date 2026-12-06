"""Foreign GPU workload detector: Windows PDH counters, read only. Loads nothing on the GPU.

`python -m leeroy_mind.gputrain.foreign --seconds N [--names]` prints one counts-only line per sample;
`--names` adds image names to the terminal only. Logs carry pids, counts and codes, never image names.

Never foreign: the run's own pids, Ollama (its image names and every process whose parent chain reaches one,
so its llama-server.exe runners count while a llama-server of his own does not), dwm.exe, and the kernel
pseudo-processes KERNEL_PIDS (pid 8 "System" reports every shared allocation as its own dedicated usage, 34 GB
on a 24 GB card, and has no image name)."""
from __future__ import annotations

import argparse
import asyncio
import ctypes
import os
import re
import statistics
import subprocess
import sys
import time
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass

FOREIGN_MB = 1024
FOREIGN_UTIL = 15.0  # strict bar, for pids that started after the baseline
BASELINE_UTIL = 40.0  # relaxed bar for pids present at the baseline: his idle browser sits at 15-24% for minutes
ACTIVE_UTIL = 5.0  # a baseline pid holding FOREIGN_MB must also be doing this much work
SUSTAIN = 2
CROSS_MB = 1536
SAMPLE_S = 5.0
PREFLIGHT_S = 30.0
CLEAR_S = 300.0
PREFLIGHT_SAMPLES = 6
OLLAMA_DEPTH = 4  # parent levels walked to find an Ollama process above a pid

ALWAYS_FOREIGN = frozenset({"wow.exe"})
DESKTOP = frozenset({"dwm.exe"})
# The System pseudo-process (observed as pid 8 here) reports every shared allocation as its own dedicated usage
# (34 GB on a 24 GB card) and has no image name to read; it is not a program of his.
KERNEL_PIDS = frozenset({0, 4, 8})
OLLAMA = frozenset({"ollama.exe", "ollama app.exe", "ollama_llama_server.exe"})

_INSTANCE = re.compile(r"^pid_(\d+)_luid_0x[0-9a-fA-F]+_0x[0-9a-fA-F]+_phys_\d+(?:_eng_\d+_engtype_(.+))?$")


def parse_instance(name: str) -> tuple[int, str | None] | None:
    m = _INSTANCE.match(name)
    return (int(m.group(1)), m.group(2)) if m else None


def _over(u: ProcUse, baseline: bool = False) -> bool:
    """Two bars. A pid not present at the baseline sample (it started after the go: a game, a render) uses the strict
    bar: FOREIGN_MB dedicated or FOREIGN_UTIL percent. A pid present at the baseline (his idle desktop) uses the
    relaxed bar: BASELINE_UTIL percent, or FOREIGN_MB together with ACTIVE_UTIL percent; its idle allocation is
    baseline, and growth beyond it is caught by the unattributed-VRAM cross-check."""
    if baseline:
        return u.util >= BASELINE_UTIL or (u.dedicated_mb >= FOREIGN_MB and u.util >= ACTIVE_UTIL)
    return u.dedicated_mb >= FOREIGN_MB or u.util >= FOREIGN_UTIL


def _counted(engtype: str) -> bool:
    return engtype == "3D" or engtype.startswith("Compute") or engtype == "Cuda"


def util_of(by_engtype: dict[str, float]) -> float:
    """Max over the counted engine types (3D, Compute*, Cuda) of each type's summed utilization."""
    return max((v for k, v in by_engtype.items() if _counted(k)), default=0.0)


@dataclass(frozen=True)
class ProcUse:
    pid: int
    dedicated_mb: int
    util: float


@dataclass(frozen=True)
class Finding:
    pids: tuple[int, ...]
    vram_mb: int
    util: float
    cross: bool


class _Value(ctypes.Union):
    _fields_ = [("longValue", ctypes.c_long), ("doubleValue", ctypes.c_double),
                ("largeValue", ctypes.c_longlong), ("ptr", ctypes.c_void_p)]


class _FmtValue(ctypes.Structure):
    _fields_ = [("CStatus", ctypes.c_uint32), ("v", _Value)]


class _Item(ctypes.Structure):
    _fields_ = [("name", ctypes.c_wchar_p), ("value", _FmtValue)]


_PDH_FMT_DOUBLE = 0x200
_PDH_FMT_LARGE = 0x400
_PDH_MORE_DATA = 0x800007D2


class PdhSource:
    """GPU Process Memory and GPU Engine counters per pid. Raises OSError("pdh") off Windows or on failure."""
    MEM = r"\GPU Process Memory(*)\Dedicated Usage"
    ENG = r"\GPU Engine(*)\Utilization Percentage"

    def __init__(self) -> None:
        self._pdh = None
        self._query = ctypes.c_void_p()
        self._mem = ctypes.c_void_p()
        self._eng = ctypes.c_void_p()
        self._primed = False

    def _open(self) -> None:
        if sys.platform != "win32":
            raise OSError("pdh")
        pdh = ctypes.WinDLL("pdh.dll")
        if pdh.PdhOpenQueryW(None, 0, ctypes.byref(self._query)) != 0:
            raise OSError("pdh")
        for path, h in ((self.MEM, self._mem), (self.ENG, self._eng)):
            if pdh.PdhAddEnglishCounterW(self._query, path, 0, ctypes.byref(h)) != 0:
                raise OSError("pdh")
        self._pdh = pdh

    def _items(self, handle, fmt: int) -> list[_Item]:
        size, count = ctypes.c_uint32(0), ctypes.c_uint32(0)
        rc = self._pdh.PdhGetFormattedCounterArrayW(handle, fmt, ctypes.byref(size), ctypes.byref(count), None)
        if (rc & 0xFFFFFFFF) != _PDH_MORE_DATA:
            if rc == 0 and count.value == 0:
                return []
            raise OSError("pdh")
        buf = ctypes.create_string_buffer(size.value)
        rc = self._pdh.PdhGetFormattedCounterArrayW(handle, fmt, ctypes.byref(size), ctypes.byref(count), buf)
        if rc != 0:
            raise OSError("pdh")
        arr = (_Item * count.value).from_buffer(buf)
        return [_Item(i.name, i.value) for i in arr]

    def sample(self) -> dict[int, ProcUse]:
        if self._pdh is None:
            self._open()
        if not self._primed:
            self._pdh.PdhCollectQueryData(self._query)
            time.sleep(0.5)
            self._primed = True
        if self._pdh.PdhCollectQueryData(self._query) != 0:
            raise OSError("pdh")
        mem: dict[int, int] = {}
        for it in self._items(self._mem, _PDH_FMT_LARGE):
            p = parse_instance(it.name or "")
            if p and it.value.CStatus in (0, 0x00000001):
                mem[p[0]] = mem.get(p[0], 0) + it.value.v.largeValue
        eng: dict[int, dict[str, float]] = {}
        for it in self._items(self._eng, _PDH_FMT_DOUBLE):
            p = parse_instance(it.name or "")
            if p and p[1] and it.value.CStatus in (0, 0x00000001):
                d = eng.setdefault(p[0], {})
                d[p[1]] = d.get(p[1], 0.0) + it.value.v.doubleValue
        return {pid: ProcUse(pid, int(mem.get(pid, 0) // (1024 * 1024)), util_of(eng.get(pid, {})))
                for pid in set(mem) | set(eng)}


def parent_map() -> dict[int, int]:
    """pid -> parent pid from a Toolhelp snapshot. Empty off Windows or on failure."""
    if sys.platform != "win32":
        return {}

    class Entry(ctypes.Structure):
        _fields_ = [("dwSize", ctypes.c_uint32), ("cntUsage", ctypes.c_uint32), ("th32ProcessID", ctypes.c_uint32),
                    ("th32DefaultHeapID", ctypes.c_size_t), ("th32ModuleID", ctypes.c_uint32),
                    ("cntThreads", ctypes.c_uint32), ("th32ParentProcessID", ctypes.c_uint32),
                    ("pcPriClassBase", ctypes.c_long), ("dwFlags", ctypes.c_uint32),
                    ("szExeFile", ctypes.c_wchar * 260)]

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateToolhelp32Snapshot.restype = ctypes.c_void_p
    k32.CreateToolhelp32Snapshot.argtypes = [ctypes.c_uint32, ctypes.c_uint32]
    k32.Process32FirstW.argtypes = k32.Process32NextW.argtypes = [ctypes.c_void_p, ctypes.POINTER(Entry)]
    k32.CloseHandle.argtypes = [ctypes.c_void_p]
    snap = k32.CreateToolhelp32Snapshot(0x2, 0)
    if not snap or snap == ctypes.c_void_p(-1).value:
        return {}
    out: dict[int, int] = {}
    try:
        e = Entry()
        e.dwSize = ctypes.sizeof(Entry)
        ok = k32.Process32FirstW(snap, ctypes.byref(e))
        while ok:
            out[e.th32ProcessID] = e.th32ParentProcessID
            ok = k32.Process32NextW(snap, ctypes.byref(e))
    finally:
        k32.CloseHandle(snap)
    return out


def used_mb() -> int | None:
    try:
        r = subprocess.run(["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
                           capture_output=True, text=True, timeout=10)
        return int(r.stdout.strip().splitlines()[0]) if r.returncode == 0 else None
    except (OSError, ValueError, IndexError, subprocess.SubprocessError):
        return None


def image_names(pids: Iterable[int]) -> dict[int, str]:
    out: dict[int, str] = {}
    if sys.platform != "win32":
        return out
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.OpenProcess.restype = ctypes.c_void_p
    k32.OpenProcess.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32]
    k32.CloseHandle.argtypes = [ctypes.c_void_p]
    k32.QueryFullProcessImageNameW.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_wchar_p,
                                               ctypes.POINTER(ctypes.c_uint32)]
    for pid in pids:
        h = k32.OpenProcess(0x1000, 0, pid)
        if not h:
            continue
        try:
            buf = ctypes.create_unicode_buffer(1024)
            n = ctypes.c_uint32(1024)
            if k32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(n)):
                out[pid] = buf.value.replace("\\", "/").rsplit("/", 1)[-1].lower()
        finally:
            k32.CloseHandle(h)
    return out


class Detector:
    def __init__(self, source, *, own: Callable[[], frozenset[int]], names=image_names, used=used_mb,
                 parents: Callable[[], dict[int, int]] = parent_map) -> None:
        self.source = source
        self._own = own
        self._names = names
        self._used = used
        self._parents = parents
        self.baseline_mb = 0
        self.baseline_pids: frozenset[int] = frozenset()
        self._streak: dict[int, int] = {}
        self._cross_streak = 0
        self.last_foreign = 0
        self.last_own = 0

    @staticmethod
    def _chain(pid: int, ppid: dict[int, int]) -> list[int]:
        out: list[int] = []
        for _ in range(OLLAMA_DEPTH):
            pid = ppid.get(pid, 0)
            if not pid or pid in out:
                break
            out.append(pid)
        return out

    def _split(self, procs: dict[int, ProcUse]):
        images = self._names(list(procs))
        own = set(self._own())
        ollama = {p for p, n in images.items() if n in OLLAMA}
        ppid = self._parents()
        ancestors = {a for p in procs for a in self._chain(p, ppid)}
        roots = {p for p, n in self._names(sorted(ancestors - set(images))).items() if n in OLLAMA} | ollama
        ollama |= {p for p in procs if roots & set(self._chain(p, ppid))}
        desktop = {p for p, n in images.items() if n in DESKTOP}
        return images, own | ollama, own | ollama | desktop | KERNEL_PIDS

    def baseline_of(self, procs: dict[int, ProcUse], used: int | None) -> int | None:
        if used is None:
            return None
        _, attributed, _ = self._split(procs)
        return used - sum(u.dedicated_mb for p, u in procs.items() if p in attributed)

    async def preflight(self, sleep: Callable[[float], Awaitable[None]]) -> Finding | None:
        found: Finding | None = None
        bases: list[int] = []
        seen: set[int] = set()
        for i in range(PREFLIGHT_SAMPLES):
            if i:
                await sleep(SAMPLE_S)
            procs = self.source.sample()
            used = self._used()
            seen |= set(procs)
            found = self._classify(procs, None) or found  # no cross-check while the baseline is measured
            b = self.baseline_of(procs, used)
            if b is not None:
                bases.append(b)
        self.baseline_pids = frozenset(seen)
        if bases:
            self.baseline_mb = int(statistics.median(bases))
        return found

    def observe(self) -> Finding | None:
        return self._classify(self.source.sample(), self._used())

    def _classify(self, procs: dict[int, ProcUse], used: int | None) -> Finding | None:
        images, attributed, not_foreign = self._split(procs)
        self.last_own = len(not_foreign & set(procs))
        hot: list[ProcUse] = []
        streak: dict[int, int] = {}
        for pid, u in procs.items():
            if pid in not_foreign:
                continue
            if images.get(pid) in ALWAYS_FOREIGN:
                hot.append(u)
                continue
            if _over(u, pid in self.baseline_pids):
                streak[pid] = self._streak.get(pid, 0) + 1
                if streak[pid] >= SUSTAIN:
                    hot.append(u)
        self._streak = streak
        self.last_foreign = len(hot)
        if hot:
            self._cross_streak = 0
            return Finding(tuple(sorted(u.pid for u in hot)), sum(u.dedicated_mb for u in hot),
                           round(sum(u.util for u in hot), 1), False)
        if used is not None:
            own_mb = sum(u.dedicated_mb for p, u in procs.items() if p in attributed)
            if used - own_mb - self.baseline_mb > CROSS_MB:
                self._cross_streak += 1
                if self._cross_streak >= SUSTAIN:
                    return Finding((), used - own_mb - self.baseline_mb, 0.0, True)
                return None
        self._cross_streak = 0
        return None

    def names_of(self, finding: Finding) -> list[str]:
        """Console only; never log these."""
        names = self._names(list(finding.pids))
        return sorted(names[p] for p in finding.pids if p in names)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m leeroy_mind.gputrain.foreign")
    ap.add_argument("--seconds", type=float, default=15.0)
    ap.add_argument("--names", action="store_true", help="print image names to the terminal")
    a = ap.parse_args(argv)
    det = Detector(PdhSource(), own=lambda: frozenset({os.getpid()}))
    end = time.monotonic() + a.seconds
    first = True  # the first sample sets the baseline, as preflight does
    while True:
        procs = det.source.sample()
        used = det._used()
        if first:
            det.baseline_mb = det.baseline_of(procs, used) or 0
            det.baseline_pids = frozenset(procs)
            first = False
        f = det._classify(procs, used)
        over = [u for u in procs.values() if _over(u, u.pid in det.baseline_pids)]
        line = (f"pids_over={len(over)} max_mb={max((u.dedicated_mb for u in procs.values()), default=0)} "
                f"max_util={max((u.util for u in procs.values()), default=0.0):.1f} used_mb={used} "
                f"foreign={det.last_foreign} own={det.last_own} cross={bool(f and f.cross)}")
        if a.names:
            line += " names=" + ",".join(sorted(det._names([u.pid for u in over]).values()))
        print(line, flush=True)
        if time.monotonic() + SAMPLE_S > end:
            break
        time.sleep(SAMPLE_S)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
