"""Website-pipeline test, step 1 (run with the REPO venv, cwd = spherex-lens).

Calls the website's own app.get_dashboard(target, source="cache") for each field, exactly as the
site does, and captures the 61 v18 features + score of every detection the website scores.
Writes webtest/out/<field>.npz.  Nothing in the repo is written (feature cache off).
Usage:  ..\\spherex-lens\\.venv\\Scripts\\python.exe run_website.py [fields...]
"""
import glob, json, os, sys, time, traceback
os.environ["SPHEREX_ML_FEATURE_CACHE"] = "0"
os.environ["SPHEREX_SNAPSHOT_READS"] = "0"        # local data_cache only, never the Cloud snapshot
REPO = r"C:/Users/User/spherex-lens"
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "out")
os.makedirs(OUT, exist_ok=True)
os.chdir(REPO); sys.path.insert(0, REPO)

import numpy as np                                  # noqa: E402
import app                                          # noqa: E402
from spherexlens.ml import v18, serve               # noqa: E402

CAP = {}
_orig = v18.vectors


def _spy(detections, ctx):
    F, on_star = _orig(detections, ctx)
    CAP["dets"], CAP["F"], CAP["on_star"] = detections, F, on_star
    CAP["order"], CAP["mjd"] = ctx.get("epoch_order"), ctx.get("epoch_mjd")
    return F, on_star


v18.vectors = _spy
fields = sys.argv[1:] or sorted(os.path.basename(f)[:-10] for f in glob.glob(os.path.join(REPO, "data_cache", "*_meta.json")))
bundle = serve.load_model(force=True)
print("model", bundle.get("version"), bundle.get("kind"))
for name in fields:
    CAP.clear(); t0 = time.time()
    try:
        payload = app.get_dashboard(target=name, source="cache")
    except Exception:
        print(name, "FAILED"); traceback.print_exc(); continue
    dets = payload.get("detections") or []
    if "F" not in CAP:
        print(name, "no v18 scoring call; detections", len(dets)); continue
    D = CAP["dets"]
    g = lambda k: np.array([d.get(k) if d.get(k) is not None else np.nan for d in D], dtype=float)
    ml = [d.get("ml") or {} for d in D]
    p = np.array([m.get("real_bogus", np.nan) for m in ml], float)
    tier = np.array([m.get("tier") or "" for m in ml])
    kind = np.array([str(d.get("kind") or d.get("type") or "") for d in D])
    ast = np.array([bool((d.get("asteroid") or {}).get("match") or d.get("asteroid_match")) for d in D])
    np.savez(os.path.join(OUT, f"{name}.npz"), F=CAP["F"], on_star=np.asarray(CAP["on_star"]), p=p, tier=tier,
             ra=g("ra"), dec=g("dec"), snr=g("snr"), kind=kind, asteroid=ast,
             order=np.array(CAP["order"] or [], dtype=object), mjd=json.dumps(CAP["mjd"] or {}, default=str))
    print(f"{name:16s} dets={len(D):4d} scored={np.isfinite(p).sum():4d} cand={(tier=='candidate').sum():3d} "
          f"review={(tier=='review').sum():3d} order={CAP['order']} {time.time()-t0:.0f}s", flush=True)
