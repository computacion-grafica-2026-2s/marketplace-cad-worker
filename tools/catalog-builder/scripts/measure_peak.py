"""Run a command and report wall time and the peak RSS of the whole process tree (sampled every 50 ms).

Usage: python scripts/measure_peak.py -- catalog-builder build --group demo --out out
"""

from __future__ import annotations

import subprocess
import sys
import time

import psutil


def main(argv: list[str]) -> int:
    if "--" in argv:
        argv = argv[argv.index("--") + 1 :]
    if not argv:
        print(__doc__)
        return 2
    start = time.perf_counter()
    proc = subprocess.Popen(argv)
    root = psutil.Process(proc.pid)
    peak = 0
    while proc.poll() is None:
        try:
            total = root.memory_info().rss
            for child in root.children(recursive=True):
                try:
                    total += child.memory_info().rss
                except psutil.Error:
                    continue
            peak = max(peak, total)
        except psutil.Error:
            pass
        time.sleep(0.05)
    print(
        f"\n[measure_peak] exit={proc.returncode} wall={time.perf_counter() - start:.1f}s "
        f"peak_rss_tree={peak / 1048576:.0f} MB",
        file=sys.stderr,
    )
    return int(proc.returncode)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
