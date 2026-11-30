"""S7 look-alike test for plant23: can a model tell planted changes from real catalogued changes?
Training fields only, GroupKFold(6) by field, the model's own inputs.  Matched on what the host choice / change size
decides (|frac change|, brightness, S/N, masked?, colour), so what is left is how the CHANGE looks.
PASS (decided before the run): matched AUC <= 0.70 with all inputs AND with the difference-image shape inputs only.
usage: python adv23.py [plant glob, default p23_*.json]"""
import os as _os, sys as _sys; _sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))  # run from experiments/: modules and data live in train21/
import json, os, sys
import numpy as np
from sklearn.metrics import roc_auc_score

os.environ["SHARE_PLANT"] = "0.5"
if len(sys.argv) > 1:
    os.environ["PLANT_GLOB"] = sys.argv[1]
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))   # experiments/ -> train21/; sys.path.insert(0, HERE)
sys.argv = sys.argv[:1]
import adv22 as A                                          # noqa: E402  (oof_auc)
T2 = A.T2; B = T2.B


def qb(v, k):
    v = np.nan_to_num(v, nan=np.nanmedian(v)); e = np.quantile(v, np.linspace(0, 1, k + 1))
    return np.clip(np.searchsorted(e, v, side="right") - 1, 0, k - 1)


def main():
    R, _, _ = T2.load()
    keep = [r for r in R if not r["test"] and ((r["src"] == "planted") or (r["src"] == "real" and r["y"] == 1))]
    X = np.array([r["x"] for r in keep], np.float32)[:, B.USED]; y = np.array([r["src"] == "planted" for r in keep], int)
    g = np.array([r["group"] for r in keep]); names = [B.NAMES[i] for i in B.USED]; ix = {n: j for j, n in enumerate(names)}
    cell = (qb(np.abs(X[:, ix["der2"]]), 4) * 1000 + qb(X[:, ix["der4"]], 4) * 100 + qb(X[:, ix["snr"]], 3) * 10
            + (np.nan_to_num(X[:, ix["masked_frac"]]) > 0.5))
    w = np.zeros(len(y))
    for c in np.unique(cell):
        m0, m1 = (cell == c) & (y == 0), (cell == c) & (y == 1)
        if m0.sum() >= 2 and m1.sum() >= 2:
            w[m0] = 1 / m0.sum(); w[m1] = 1 / m1.sum()
    u = w > 0; wu = w[u] / w[u].mean()
    img = [n for n in names if n.startswith(("d_", "p2_", "fwhm", "ellip", "psf_chi2", "dipole", "e2_", "e3_"))]
    out = dict(n_planted=int(y.sum()), n_real=int((1 - y).sum()),
               matched=dict(planted=int((u & (y == 1)).sum()), real=int((u & (y == 0)).sum())),
               auc_unmatched=A.oof_auc(X, y, g),
               auc_matched=A.oof_auc(X[u], y[u], g[u], wu),
               auc_matched_image_shape_only=A.oof_auc(X[u][:, [ix[n] for n in img]], y[u], g[u], wu))
    s = []
    for n in names:
        x = np.nan_to_num(X[u, ix[n]], nan=-999)
        if np.ptp(x) == 0:
            continue
        a = roc_auc_score(y[u], x, sample_weight=wu)
        s.append((n, round(float(max(a, 1 - a)), 3), round(float(np.nanmedian(X[u & (y == 1), ix[n]])), 3),
                  round(float(np.nanmedian(X[u & (y == 0), ix[n]])), 3)))
    out["top_after_match (name, auc, median planted, median real)"] = sorted(s, key=lambda t: -t[1])[:10]
    out["PASS"] = out["auc_matched"] <= 0.70 and out["auc_matched_image_shape_only"] <= 0.70
    print(json.dumps(out, indent=1))
    json.dump(out, open(os.path.join(HERE, "results", "adv23.json"), "w"), indent=1)


if __name__ == "__main__":
    main()
