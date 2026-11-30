"""C21 = train20/c1_null_website.py with the red/blue stacks on (run with SPHEREX_DETECTION_STACKS=all,blue,red) and stack/stack_s per row.
C1: empty-sky test in WEBSITE mode.

The repo's null test compares 1 exposure with 1 exposure in one detector band. The website compares a
multi-detector co-add of each visit. Here each visit's exposures are split per detector (one of the two
exposures in every slot goes to half A, the other to half B), and the two halves are co-added across ALL
detectors, then subtracted, detected, sorted by the website's rules and scored by v18 -- exactly the
website's comparison, with nothing able to change between the halves.

Output: train20/out/c1_null_<field>.json (one row per detection, with features for training).
Usage (repo venv, cwd = spherex-lens):  python c1_null_website.py [fields...]
"""
import json, os, sys, time, numpy as np
sys.path.insert(0, r"C:/Users/User/spherex-lens")
os.environ.setdefault("SPHEREX_ML_FEATURE_CACHE", "0")
from spherexlens.eval import harness, null_test as N
from spherexlens.ml import serve, v18
from catalog_tools import propagate_catalogs
from step4_triage import triage
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from spherexlens.ml import v19feat

SIGMA = float(os.environ["C1_SIGMA"]) if os.environ.get("C1_SIGMA") else None     # detection cut; None = config
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "out")
os.makedirs(OUT, exist_ok=True)
N_SPLITS = int(os.environ.get("C1_SPLITS", 6))
rng = np.random.default_rng(20261125)
bundle = serve.load_model(force=True)
fields = sys.argv[1:] or harness.list_fields("data_cache")

for t in fields:
    t0 = time.time()
    field = harness.load_field("data_cache", t)
    mjds = [x["mjd"] for x in field["exposures"] if x.get("mjd")]
    cats = propagate_catalogs(field.get("catalogs") or {}, float(np.mean(mjds)) if mjds else None)
    groups = harness.groups_by_epoch_band(field)
    epochs = sorted({k[0] for k in groups})
    rows, reals = [], []
    for ep in epochs:
        slots = {k: v for k, v in groups.items() if k[0] == ep and len(v) >= 2}
        if len(slots) < 1:           # same rule as spherexlens.eval.null_test.eligible_epochs
            continue
        for s in range(N_SPLITS):
            A, B = [], []
            for k, exps in slots.items():
                perm = rng.permutation(len(exps)); h = len(exps) // 2
                A += [exps[i] for i in perm[:h]]; B += [exps[i] for i in perm[h:]]
            r = N.null_realisation(field, A, B, sigma=SIGMA, keep_ctx=True)
            if r is None:
                continue
            frac = float(field["npix"] ** 2) / max(r["valid_npix"], 1)
            reals.append({"epoch": ep, "split": s, "n_a": len(A), "n_b": len(B), "n_det": len(r["detections"]),
                          "area_scale": frac})
            dets, ctx = r["detections"], r.get("ctx")
            if not dets or ctx is None:
                continue
            serve.score_detections(dets, ctx, bundle)
            F, on_star = v18.vectors(dets, ctx)
            X = v19feat.extra(dets, ctx, {0: A, 1: B}, 0, 1)
            for d, f, st, xe in zip(dets, F, on_star, X):
                try:
                    cat = triage(d, field["ra"], field["dec"], field["npix"], field["pixscale"], cats,
                                 wcs=field["wcs"], context={"baseline_years": None}).get("category")
                except Exception:
                    cat = None
                ml = d.get("ml") or {}
                rows.append({"field": t, "epoch": ep, "split": s, "cat": cat, "p": ml.get("real_bogus"),
                             "kind": d.get("kind"), "snr": d.get("snr"), "on_star": bool(st), "stack": d.get("stack", "all"), "stack_s": d.get("stack_s") or {},
                             "area_scale": frac, "F": [None if not np.isfinite(x) else float(x) for x in f],
                             "X": [None if not np.isfinite(x) else float(x) for x in xe]})
    json.dump({"field": t, "realisations": reals, "rows": rows},
              open(os.path.join(OUT, f"c21_null_{t}.json"), "w"))
    print(f"{t:16s} realisations={len(reals):3d} detections={len(rows):5d} [{time.time() - t0:.0f}s]", flush=True)
print("done")
