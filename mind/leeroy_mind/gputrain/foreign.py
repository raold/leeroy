"""Foreign GPU workload detector: Windows PDH counters, read only. Loads nothing on the GPU.

`python -m leeroy_mind.gputrain.foreign --seconds N [--names]` prints one counts-only line per sample;
`--names` adds image names to the terminal only. Logs carry pids, counts and codes, never image names.

Never foreign: the run's own pids, Ollama (its image names and every process whose parent chain reaches one,
so its llama-server.exe runners count while a llama-server of his own does not), dwm.exe, and the kernel
pseudo-processes KERNEL_PIDS (pid 8 "System" reports every shared allocation as its own dedicated usage, 34 GB
on a 24 GB card, and has no image name).

Caller contract. A sample that fails raises OSError("pdh"): PDH missing or erroring, a sample with no counter rows
at all (a machine with a display always has some), or one where every row had a bad status. Dropped bad rows are
counted in PdhSource.bad_rows. A failed sample is NEVER "nothing foreign": the caller must REFUSE before a run
and PAUSE during one, and clear nothing on it.

Baseline. The cross-check compares nvidia-smi's used VRAM with the attributed processes plus a baseline that only a
preflight measures (the median of its samples that had a reading). Until one does, baseline_mb is None: a preflight
in which nvidia-smi never answered raises OSError("no_baseline") (REFUSE), every preflight starts by forgetting the
previous baseline, and observe raises OSError("no_baseline") while there is none. A missing reading is never zero.

Blocking: PdhSource.sample (it sleeps 0.5 s once to prime the rate counter) and used_mb (runs nvidia-smi) block, as
do image_names and parent_map; async callers must run Detector.observe in a thread. Detector.preflight takes each of
its samples, with their classification, in a thread itself."""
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


def _load_pdh():
    if sys.platform != "win32":
        raise OSError("pdh")
    return ctypes.WinDLL("pdh.dll")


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
        self.bad_rows = 0

    def _open(self) -> None:
        pdh = _load_pdh()
        query = ctypes.c_void_p()
        if pdh.PdhOpenQueryW(None, 0, ctypes.byref(query)) != 0:
            raise OSError("pdh")
        try:
            for path, h in ((self.MEM, self._mem), (self.ENG, self._eng)):
                if pdh.PdhAddEnglishCounterW(query, path, 0, ctypes.byref(h)) != 0:
                    raise OSError("pdh")
        except BaseException:
            pdh.PdhCloseQuery(query)  # an opened query is closed on every failure, or each retry leaks one
            raise
        self._pdh, self._query, self._primed = pdh, query, False

    def _items(self, handle, fmt: int) -> list[_Item]:
        for attempt in (0, 1):  # an instance can appear between the size call and the data call: retry once
            size, count = ctypes.c_uint32(0), ctypes.c_uint32(0)
            rc = self._pdh.PdhGetFormattedCounterArrayW(handle, fmt, ctypes.byref(size), ctypes.byref(count), None)
            if (rc & 0xFFFFFFFF) != _PDH_MORE_DATA:
                if rc == 0 and count.value == 0:
                    return []
                raise OSError("pdh")
            buf = ctypes.create_string_buffer(size.value)
            rc = self._pdh.PdhGetFormattedCounterArrayW(handle, fmt, ctypes.byref(size), ctypes.byref(count), buf)
            if (rc & 0xFFFFFFFF) == _PDH_MORE_DATA and not attempt:
                continue
            if rc != 0:
                raise OSError("pdh")
            arr = (_Item * count.value).from_buffer(buf)
            return [_Item(i.name, i.value) for i in arr]
        raise OSError("pdh")

    def close(self) -> None:
        if self._pdh is not None and self._query:
            self._pdh.PdhCloseQuery(self._query)
        self._pdh = None
        self._query = ctypes.c_void_p()

    def __del__(self) -> None:
        try:
            self.close()
        except Exception:
            pass

    def sample(self) -> dict[int, ProcUse]:
        if self._pdh is None:
            self._open()
        if not self._primed:
            self._pdh.PdhCollectQueryData(self._query)
            time.sleep(0.5)
            self._primed = True
        if self._pdh.PdhCollectQueryData(self._query) != 0:
            raise OSError("pdh")
        out, self.bad_rows = fold(self._items(self._mem, _PDH_FMT_LARGE), self._items(self._eng, _PDH_FMT_DOUBLE))
        return out


def fold(mem_items, eng_items) -> tuple[dict[int, ProcUse], int]:
    """Counter rows to per-pid use, and the count of rows dropped for a bad CStatus. Raises OSError("pdh") when
    there are no rows at all or every row is bad: that is a failed sample, never "nothing foreign"."""
    rows = list(mem_items) + list(eng_items)
    mem: dict[int, int] = {}
    eng: dict[int, dict[str, float]] = {}
    bad = good = 0
    for it in mem_items:
        p = parse_instance(it.name or "")
        if not p:
            continue
        if it.value.CStatus not in (0, 1):
            bad += 1
            continue
        good += 1
        mem[p[0]] = mem.get(p[0], 0) + it.value.v.largeValue
    for it in eng_items:
        p = parse_instance(it.name or "")
        if not p or not p[1]:
            continue
        if it.value.CStatus not in (0, 1):
            bad += 1
            continue
        good += 1
        d = eng.setdefault(p[0], {})
        d[p[1]] = d.get(p[1], 0.0) + it.value.v.doubleValue
    if not rows or not good:
        raise OSError("pdh")
    return ({pid: ProcUse(pid, int(mem.get(pid, 0) // (1024 * 1024)), util_of(eng.get(pid, {})))
             for pid in set(mem) | set(eng)}, bad)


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
        self.baseline_mb: int | None = None  # measured by a preflight; None is unknown, never zero
        self.baseline_keys: frozenset[tuple[int, str | None]] = frozenset()  # (pid, image); unreadable image is None
        self._streak: dict[int, int] = {}
        self._cross_streak = 0
        self.last_foreign = 0
        self.last_own = 0
        self.preflight_bad_rows = 0  # rows dropped for a bad status over the last preflight's samples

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

    def keys_of(self, procs: dict[int, ProcUse]) -> frozenset[tuple[int, str | None]]:
        images = self._names(list(procs))
        return frozenset((pid, images.get(pid)) for pid in procs)

    async def preflight(self, sleep: Callable[[float], Awaitable[None]]) -> Finding | None:
        """PREFLIGHT_SAMPLES samples SAMPLE_S apart (25 s, within PREFLIGHT_S). The pids of the FIRST sample are the
        baseline (his idle desktop) and use the relaxed bar; a pid that first appears later uses the strict bar.
        Returns the last Finding, or None. A failed sample raises OSError("pdh"), and a preflight in which nvidia-smi
        never answered raises OSError("no_baseline"): REFUSE the run, never clear. Rows dropped for a bad status in
        any of the samples add up in `preflight_bad_rows` (a partial preflight). Each sample runs in a thread.
        Cancelling the preflight does not stop a sample already in its thread: it finishes and still updates the
        detector's state, so callers serialize detector calls (the runner waits for its `_inflight` call first)."""
        found: Finding | None = None
        bases: list[int] = []
        self._streak = {}
        self.baseline_keys = frozenset()
        self.baseline_mb = None  # never the previous preflight's: unknown until this one measures it
        self.preflight_bad_rows = 0
        for i in range(PREFLIGHT_SAMPLES):
            if i:
                await sleep(SAMPLE_S)
            f, b = await asyncio.to_thread(self._preflight_sample, not i)
            found = f or found
            if b is not None:
                bases.append(b)
        if not bases:
            raise OSError("no_baseline")
        self.baseline_mb = int(statistics.median(bases))
        return found

    def _preflight_sample(self, first: bool) -> tuple[Finding | None, int | None]:
        """One preflight sample (blocking; preflight runs it in a thread): its Finding, and its baseline."""
        procs = self._checked(self.source.sample())
        bad = getattr(self.source, "bad_rows", 0)
        self.preflight_bad_rows += bad if isinstance(bad, int) else 0
        used = self._used()
        if first:
            self.baseline_keys = self.keys_of(procs)
        found = self._classify(procs, None)  # no cross-check while the baseline is measured
        return found, self.baseline_of(procs, used)

    @staticmethod
    def _checked(procs: dict[int, ProcUse]) -> dict[int, ProcUse]:
        if not procs:
            raise OSError("pdh")  # an empty sample is a failed one, not "nothing foreign"
        return procs

    def observe(self) -> Finding | None:
        """One sample. Raises OSError("pdh") on a failed or empty sample: the caller PAUSES during a run (REFUSES
        before one), and must never treat the failure as clear. Without a preflight's baseline it raises
        OSError("no_baseline"): the cross-check cannot run, and unknown is never clear."""
        if self.baseline_mb is None:
            raise OSError("no_baseline")
        return self._classify(self._checked(self.source.sample()), self._used())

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
            if _over(u, (pid, images.get(pid)) in self.baseline_keys):
                streak[pid] = self._streak.get(pid, 0) + 1
                if streak[pid] >= SUSTAIN:
                    hot.append(u)
        self._streak = streak
        self.last_foreign = len(hot)
        if hot:
            self._cross_streak = 0
            return Finding(tuple(sorted(u.pid for u in hot)), sum(u.dedicated_mb for u in hot),
                           round(sum(u.util for u in hot), 1), False)
        if used is not None and self.baseline_mb is not None:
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
    src = PdhSource()
    try:
        return _run(src, a)
    except OSError:
        print("sample_failed code=pdh", flush=True)
        return 1
    finally:
        src.close()


def _run(src: PdhSource, a) -> int:
    det = Detector(src, own=lambda: frozenset({os.getpid()}))
    end = time.monotonic() + a.seconds
    first = True  # the first sample sets the baseline, as preflight does
    while True:
        procs = det._checked(det.source.sample())
        used = det._used()
        if first:
            det.baseline_mb = det.baseline_of(procs, used)  # None: no cross-check, never a zero baseline
            det.baseline_keys = det.keys_of(procs)
            first = False
        f = det._classify(procs, used)
        imgs = det._names(list(procs))
        over = [u for u in procs.values() if _over(u, (u.pid, imgs.get(u.pid)) in det.baseline_keys)]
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
