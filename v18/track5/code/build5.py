"""Build raw astexam8 field files with Track 3's exact builder (track3/build3.build: harness co-add of ONE exposure per
epoch, ZOGY, detect, v16 features X/stamps/CF/COL, split-blob pair_feats).  Only the output folders are redirected
to track5 (module globals patched in every worker).  Labels are (re)done later by label5.py.
    python build5.py "<spec glob>" [out_dir]
"""
import glob
import json
import os
import sys
import traceback

import t5
import build3

RAW = os.environ.get("BUILD_OUT", os.path.join(t5.HERE, "raw8"))
FIELDS = os.environ.get("BUILD_FIELDS", os.path.join(t5.HERE, "fields"))
os.makedirs(RAW, exist_ok=True); os.makedirs(FIELDS, exist_ok=True)
build3.OUT = RAW
build3.FIELDS = FIELDS


def safe(spec):
    try:
        return build3.build(spec)
    except Exception:
        return f"{spec['name']}: FAILED\n{traceback.format_exc()[-1500:]}"


def run(paths, workers):
    from concurrent.futures import ProcessPoolExecutor, as_completed
    specs = [json.load(open(p)) for p in paths]
    specs = [s for s in specs if not os.path.exists(os.path.join(RAW, f"{s['name']}.npz"))]
    print(f"{len(specs)} fields to build -> {RAW}", flush=True)
    with ProcessPoolExecutor(max_workers=workers) as pool:
        futs = [pool.submit(safe, s) for s in specs]
        for k, fut in enumerate(as_completed(futs)):
            print(k, fut.result(), flush=True)


if __name__ == "__main__":
    run(sorted(glob.glob(sys.argv[1])), int(os.environ.get("WORKERS", "3")))
