"""A2: planted sources in WEBSITE mode, with v18 inputs (61), v19 features (11) and the TRUE signal at the source.

Uses the evaluation's own run_strict_injection on each field's website co-add pair.  For every recovered source:
the 61 v18 inputs and the v19 features from a ctx built on the injected co-adds, v18's score, and the peak of
the difference map at the source (L2: S/N measured where the detection happens, not the nominal label).
Findable cells only for movers (10 and 20 "/yr; slower ones are below SPHEREx's blur).
Output: train20/out/a2_<field>.json.  Usage (repo venv):  python a2_planted.py [fields...]
"""
import copy, json, os, sys, time, numpy as np
sys.path.insert(0, r"C:/Users/User/spherex-lens")
os.environ.setdefault("SPHEREX_ML_FEATURE_CACHE", "0")
from spherexlens.eval import harness, injection as I
from spherexlens.ml import serve, v18
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import v19feat

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "out")
bundle = serve.load_model(force=True)
fields = sys.argv[1:] or harness.list_fields("data_cache")
for t in fields:
    t0 = time.time()
    f = harness.load_field("data_cache", t); pr = harness.deep_pair(f)
    if not pr:
        continue
    ea, eb = pr
    groups = harness.pair_exposures(f, ea, eb)
    stacks, noise_maps, excluded, n_bands, extras = harness.coadd(f, groups)
    psf = harness.psf_from_extras(extras, [ea, eb], [x["path"] for x in groups[ea] + groups[eb]], f["pixscale"])
    dt = harness.dt_years(f, ea, eb)
    rows, tried = [], {"n": 0}

    def on_run(dets, D, S, srcs):
        tried["n"] += len(srcs)

    def on_rec(m, cl, s):
        a, b = cl["stacks_injected"]
        ctx = harness.make_ctx(f, {ea: a, eb: b}, noise_maps, excluded, n_bands, ea, eb, cl["D"], cl["S"],
                               [m], psf, extras=extras)
        ctx["dt_years"] = dt; ctx["raw_catalogs"] = f.get("catalogs") or {}
        d = copy.deepcopy(m); d["epochs"] = (ea, eb)
        serve.score_detections([d], ctx, bundle)
        F, on_star = v18.vectors([d], ctx)
        X = v19feat.extra([d], ctx, groups, ea, eb)
        S = cl["S"]; y, x = int(round(s["y2"])), int(round(s["x2"]))
        true_s = float(np.nanmax(np.abs(S[max(y - 1, 0):y + 2, max(x - 1, 0):x + 2])))
        rows.append({"field": t, "category": s["category"], "snr_nominal": s["snr"], "mu": s["mu"], "true_s": true_s,
                     "kind": d.get("kind"), "snr": d.get("snr"), "p": (d.get("ml") or {}).get("real_bogus"),
                     "on_star": bool(on_star[0]),
                     "F": [None if not np.isfinite(v) else float(v) for v in F[0]],
                     "X": [None if not np.isfinite(v) else float(v) for v in X[0]]})

    I.run_strict_injection(stacks[ea], stacks[eb], noise_maps[ea], noise_maps[eb], psf=psf,
                           snr_grid=[5, 7, 10, 15], mu_grid=[10, 20], n_trials=12,
                           dt_years=dt, pixscale=f["pixscale"], on_recovered=on_rec, on_run=on_run)
    json.dump({"field": t, "n_planted": tried["n"], "rows": rows}, open(os.path.join(OUT, f"a2_{t}.json"), "w"))
    print(f"{t:16s} planted={tried['n']:4d} found={len(rows):4d} [{time.time() - t0:.0f}s]", flush=True)
print("done")
