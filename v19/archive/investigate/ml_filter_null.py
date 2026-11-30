"""Can the ML model remove fake candidates?  For every null-test detection (two halves of the SAME visit, so
nothing really changed) record the triage category the website would give and the v18 score.
Usage: repo venv.  python ml_filter_null.py [sigma]"""
import sys, json, collections, numpy as np
sys.path.insert(0, r"C:/Users/User/spherex-lens")
import config
from spherexlens.eval import harness, null_test as N
from spherexlens.ml import serve
from catalog_tools import propagate_catalogs
from step4_triage import triage

sigma = float(sys.argv[1]) if len(sys.argv) > 1 else None
bundle = serve.load_model(force=True)
rows = []
for t in harness.list_fields("data_cache"):
    field = harness.load_field("data_cache", t)

    def hook(r, key):
        ctx, dets = r.get("ctx"), r["detections"]
        if not dets or ctx is None:
            return
        mjds = [x["mjd"] for x in field["exposures"] if x.get("mjd")]
        cats = propagate_catalogs(field.get("catalogs") or {}, float(np.mean(mjds)) if mjds else None)
        ctx["raw_catalogs"] = field.get("catalogs") or {}
        serve.score_detections(dets, ctx, bundle)
        frac = float(field["npix"] ** 2) / max(r["valid_npix"], 1)
        for d in dets:
            try:
                cat = triage(d, field["ra"], field["dec"], field["npix"], field["pixscale"], cats,
                             wcs=field["wcs"], context={"baseline_years": None}).get("category")
            except Exception:
                cat = None
            ml = d.get("ml") or {}
            rows.append(dict(field=t, key=str(key), split=r.get("split"), cat=cat, p=ml.get("real_bogus"),
                             kind=d.get("kind"), snr=d.get("snr"), area_scale=frac))

    res = N.run_null_test(field, sigma=sigma, on_realisation=hook)
    print(t, len(res["realisations"]), "realisations", flush=True)

json.dump(rows, open(rf"C:/Users/User/spherex-ml/v19/investigate/ml_filter_null_s{sigma or 6}.json", "w"))
cand = [r for r in rows if r["cat"] in ("CANDIDATE", "POSSIBLE_UNKNOWN_ASTEROID")]
print("null detections", len(rows), "fake candidates", len(cand))
for cut in (0.2, 0.5, 0.8):
    keep = [r for r in cand if r["p"] is not None and r["p"] >= cut]
    print(f"  ML >= {cut}: {len(keep)} fake candidates left ({len(keep)/max(len(cand),1):.0%})")
print("  unscored:", sum(r["p"] is None for r in cand))
