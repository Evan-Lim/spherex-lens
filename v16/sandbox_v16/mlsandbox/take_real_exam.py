"""
THE REAL EXAM (taken once): every real-sky question from ./realexam2.

  real questions   asteroid (JPL), gaia_var / vsx / neowise_var (large-amplitude
                   variable AND a measured >= 10 % change), gaia_pm
  bogus questions  steady_star (steady catalogued star, < 3 % change)

Scored for:  version 4 (trees + image + meta combiner, calibrated)  vs  the
model that is LIVE on the website now (rb-2026.11.13-1, read-only from the
repository).  SgrA_star is reported separately: it was looked at during
development.  Writes results/REAL_EXAM.json.
"""
import glob
import json
import os
import sys

import joblib
import numpy as np

import common as C
import score_v4

REPO = r"C:\Users\User\spherex-lens"
NAMES = {20: "asteroid", 21: "gaia_var", 22: "vsx", 23: "neowise_var", 24: "gaia_pm",
         25: "unknown", 26: "steady_star"}
REAL = {20, 21, 22, 23, 24}
DEV_FIELDS = {"SgrA_star"}
NEW_FIELDS = {"Baades_Window", "M22", "M4", "Lagoon_M8", "M55", "Ophiuchus_Plane",
              "Bulge_North", "Kepler_Field", "Bulge_South", "Bulge_West", "Bulge_East", "Bulge_Plaut"}


def old_live_model(X):
    sys.path.insert(0, REPO)
    from spherexlens.ml import train as T
    latest = json.load(open(os.path.join(REPO, "ml", "models", "LATEST.json")))
    bundle = joblib.load(os.path.join(REPO, "ml", "models", latest["model"]))
    card = json.load(open(os.path.join(REPO, "ml", "models", latest["json"])))
    feats = card["features"]
    cols = [C.FEATURE_NAMES.index(f) for f in feats]
    return T.predict_proba(bundle, X[:, cols])


def block(p, y, m):
    if m.sum() == 0:
        return None
    yy, pp = y[m], p[m] >= 0.5
    tp = int((pp & (yy == 1)).sum()); fp = int((pp & (yy == 0)).sum())
    fn = int((~pp & (yy == 1)).sum()); tn = int((~pp & (yy == 0)).sum())
    return {"n": int(m.sum()), "n_real": int(yy.sum()), "n_bogus": int((yy == 0).sum()),
            "accuracy": (tp + tn) / max(len(yy), 1),
            "recall_real": tp / max(tp + fn, 1) if (yy == 1).any() else None,
            "false_alarm_rate": fp / max(fp + tn, 1) if (yy == 0).any() else None,
            "precision": tp / max(tp + fp, 1) if tp + fp else None}


def main():
    parts = []
    for p in sorted(glob.glob(os.path.join(C.HERE, "realexam2", "*.npz"))):
        d = np.load(p)
        parts.append({k: d[k] for k in d.files} | {"field": np.array([os.path.basename(p)[:-4]] * len(d["y"]))})
    E = {k: np.concatenate([q[k] for q in parts]) for k in parts[0]}
    lab = E["y"] >= 0
    y = E["y"].astype(int)
    p4, _, _ = score_v4.score_meta(E["X"].astype(np.float32), E["stamps"])
    pold = old_live_model(E["X"].astype(np.float32))
    unk = ~lab
    out = {"n_questions": int(lab.sum()), "n_real": int((lab & (y == 1)).sum()),
           "n_bogus": int((lab & (y == 0)).sum()), "fields": sorted(set(E["field"])),
           "models": {}}
    groups = {
        "ALL (except dev field)": lab & ~np.isin(E["field"], list(DEV_FIELDS)),
        "new fields only (never seen in any way)": lab & np.isin(E["field"], list(NEW_FIELDS)),
        "original fields (minus dev)": lab & ~np.isin(E["field"], list(NEW_FIELDS | DEV_FIELDS)),
        "SgrA_star (seen during development)": lab & np.isin(E["field"], list(DEV_FIELDS)),
    }
    for src in sorted(set(E["src"][lab].tolist())):
        groups[f"source: {NAMES[src]}"] = lab & (E["src"] == src) & ~np.isin(E["field"], list(DEV_FIELDS))
    for name, p in (("version 4 (new)", p4), ("old live model rb-2026.11.13-1", pold)):
        res = {g: block(p, y, m) for g, m in groups.items()}
        res["unlabelled detections scored real"] = float((p[unk] >= 0.5).mean()) if unk.any() else None
        out["models"][name] = res
    C.save("REAL_EXAM", out)
    print(f"REAL EXAM: {out['n_questions']} questions ({out['n_real']} real, {out['n_bogus']} bogus), "
          f"{len(out['fields'])} fields")
    for name, res in out["models"].items():
        print(f"\n=== {name} ===")
        for g, b in res.items():
            if isinstance(b, dict):
                r = b.get("recall_real"); f = b.get("false_alarm_rate")
                print(f"  {g:44s} n={b['n']:4d}  accuracy={b['accuracy']:.3f}  "
                      f"real caught={'-' if r is None else f'{r:.3f}'}  "
                      f"false alarms={'-' if f is None else f'{f:.3f}'}")
            elif b is not None:
                print(f"  {g:44s} {b:.3f}")


if __name__ == "__main__":
    main()
