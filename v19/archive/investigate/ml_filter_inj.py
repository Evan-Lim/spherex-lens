"""Cost side of an ML filter: of the planted sources the pipeline FINDS (eval's own injection, right kind),
what fraction does v18 score >= cut?  Each recovered detection is scored in a ctx built from the injected
co-adds, exactly like the website.  Repo venv.  python ml_filter_inj.py"""
import sys, json, copy, collections, numpy as np
sys.path.insert(0, r"C:/Users/User/spherex-lens")
from spherexlens.eval import harness, injection as I
from spherexlens.ml import serve

bundle = serve.load_model(force=True)
rows = []
for t in harness.list_fields("data_cache"):
    f = harness.load_field("data_cache", t); pr = harness.deep_pair(f)
    if not pr:
        continue
    ea, eb = pr
    base = harness.groups_by_epoch_band(f)
    groups = harness.pair_exposures(f, ea, eb)
    stacks, noise_maps, excluded, n_bands, extras = harness.coadd(f, groups)
    psf = harness.psf_from_extras(extras, [ea, eb], [x["path"] for x in groups[ea] + groups[eb]], f["pixscale"])
    dt = harness.dt_years(f, ea, eb)

    def on_rec(m, cl, s):
        a, b = cl["stacks_injected"]
        ctx = harness.make_ctx(f, {ea: a, eb: b}, noise_maps, excluded, n_bands, ea, eb, cl["D"], cl["S"],
                               [m], psf, extras=extras)
        ctx["dt_years"] = dt
        d = copy.deepcopy(m); d["epochs"] = (ea, eb)
        serve.score_detections([d], ctx, bundle)
        rows.append(dict(field=t, category=s["category"], snr=s["snr"], mu=s["mu"],
                         p=(d.get("ml") or {}).get("real_bogus")))

    I.run_strict_injection(stacks[ea], stacks[eb], noise_maps[ea], noise_maps[eb], psf=psf, n_trials=10,
                           dt_years=dt, pixscale=f["pixscale"], on_recovered=on_rec)
    print(t, len(rows), flush=True)
    json.dump(rows, open(r"C:/Users/User/spherex-ml/v19/investigate/ml_filter_inj.json", "w"))

json.dump(rows, open(r"C:/Users/User/spherex-ml/v19/investigate/ml_filter_inj.json", "w"))
for cat in ("mover", "brightening", "fading", None):
    R = [r for r in rows if cat is None or r["category"] == cat]
    P = np.array([r["p"] if r["p"] is not None else np.nan for r in R], float)
    print(cat or "ALL", "found", len(R), "unscored", int(np.isnan(P).sum()),
          *[f"kept@{c}={np.nanmean(P >= c):.1%}" for c in (0.2, 0.5, 0.8)])
