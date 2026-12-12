"""Be a polite neighbour on a machine someone is playing on: below-normal priority and a thread cap."""

from __future__ import annotations

import os
import sys


def be_polite(threads: int = 4) -> None:
    """Lower this process's priority and cap its math threads; call before numpy or torch start their pools."""
    for var in ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
        os.environ[var] = str(threads)  # outright: an inherited larger value must not win
    if sys.platform == "win32":
        import ctypes
        below_normal = 0x00004000
        kernel32 = ctypes.windll.kernel32
        kernel32.SetPriorityClass(kernel32.GetCurrentProcess(), below_normal)
    else:
        try:
            os.nice(5)
        except OSError:
            pass
