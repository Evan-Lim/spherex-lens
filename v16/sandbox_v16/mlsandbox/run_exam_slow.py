"""
Polite, sequential real-exam building: JPL answered HTTP 429 (too many
requests) when 3 fields x 8 parallel queries hit it.  One field at a time,
2 JPL queries at a time, long backoff on 429.  Re-builds fields whose asteroid
check was unavailable/partial, then any new fields.

  python run_exam_slow.py <field> [<field> ...]
"""
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor

import build_realexam2 as R                     # sets SPHEREX_CACHE etc. first
import config
from spherexlens.triage import asteroids

config.HTTP_RETRIES = 8
config.HTTP_BACKOFF_S = 15.0                    # 15, 30, 60 ... s on 429 / 5xx
asteroids._POOL = ThreadPoolExecutor(max_workers=2, thread_name_prefix="sb_ident_slow")

from spherexlens.ingest import jpl              # noqa: E402
jpl.JPLSbIdent.min_interval_s = 3.0             # at most one new query every 3 s


def main():
    for name in sys.argv[1:]:
        path = os.path.join(R.OUT, f"{name}.npz")
        if os.path.exists(path):
            os.remove(path)
        t0 = time.time()
        try:
            print(R.build_field(name, 7000 + abs(hash(name)) % 1000), flush=True)
        except Exception as e:
            print(f"{name}: FAILED {type(e).__name__}: {e}", flush=True)
        print(f"  ({time.time() - t0:.0f}s)", flush=True)


if __name__ == "__main__":
    main()
