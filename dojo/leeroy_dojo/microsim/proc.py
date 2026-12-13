"""Be a polite neighbour on a machine someone is playing on: below-normal priority and a thread cap."""

from __future__ import annotations

import os
import sys

BELOW_NORMAL_PRIORITY_CLASS = 0x00004000


def be_polite(threads: int = 4) -> None:
    """Lower this process's priority and cap its math threads; call before numpy or torch start their pools."""
    for var in ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
        os.environ[var] = str(threads)  # outright: an inherited larger value must not win
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes
        kernel32 = ctypes.windll.kernel32
        # HANDLE in and out: with ctypes' default int restype the current-process pseudo-handle (-1) is truncated to
        # 32 bits on 64-bit Windows and the call silently fails
        kernel32.GetCurrentProcess.restype = wintypes.HANDLE
        kernel32.SetPriorityClass.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        kernel32.SetPriorityClass.restype = wintypes.BOOL
        kernel32.SetPriorityClass(kernel32.GetCurrentProcess(), BELOW_NORMAL_PRIORITY_CLASS)
    else:
        try:
            os.nice(5)
        except OSError:
            pass
