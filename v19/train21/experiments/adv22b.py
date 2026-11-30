"""adv22 part 2: planted vs real with change size (der2 frac_change), brightness (der5 log_flux_b) and snr matched,
plus medians of the inputs that separate them most."""
import os as _os, sys as _sys; _sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))  # run from experiments/: modules and data live in train21/
import json, os, sys
import numpy as np
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))   # experiments/ -> train21/; sys.path.insert(0, HERE)
import adv22 as A
T2 = A.T2; B = T2.B
R, _, _ = T2.load()
keep = [r for r in R if not r["test"] and ((r["src"] == "planted") or (r["src"] == "real" and r["y"] == 1))]
X = np.array([r["x"] for r in keep], np.float32); y = np.array([r["src"] == "planted" for r in keep], int)
g = np.array([r["group"] for r in keep]); names = [B.NAMES[i] for i in B.USED]; ix = {n: j for j, n in enumerate(names)}
def qb(v, k):
    v = np.nan_to_num(v, nan=np.nanmedian(v)); e = np.quantile(v, np.linspace(0, 1, k + 1)); return np.clip(np.searchsorted(e, v, side="right") - 1, 0, k - 1)
b = qb(np.abs(X[:, ix["der2"]]), 5) * 100 + qb(X[:, ix["der5"]], 5) * 10 + qb(X[:, ix["snr"]], 4)
w = np.zeros(len(y))
for k in np.unique(b):
    m0, m1 = (b == k) & (y == 0), (b == k) & (y == 1)
    if m0.sum() >= 3 and m1.sum() >= 3:
        w[m0] = 1 / m0.sum(); w[m1] = 1 / m1.sum()
use = w > 0
out = dict(rows_matched=dict(planted=int((use & (y == 1)).sum()), real=int((use & (y == 0)).sum())),
           auc_matched=A.oof_auc(X[use], y[use], g[use], w[use] / w[use].mean()))
# which inputs still separate after matching (weighted single-input AUC)
from sklearn.metrics import roc_auc_score
s = []
for n in names:
    x = np.nan_to_num(X[use, ix[n]], nan=-999)
    if np.ptp(x) == 0: continue
    a = roc_auc_score(y[use], x, sample_weight=w[use]); s.append((n, round(float(max(a, 1 - a)), 3),
        round(float(np.nanmedian(X[use & (y == 1), ix[n]])), 3), round(float(np.nanmedian(X[use & (y == 0), ix[n]])), 3)))
out["top_after_match (name, auc, median planted, median real)"] = sorted(s, key=lambda t: -t[1])[:12]
# without the star / environment inputs: only what the difference image looks like
img = [n for n in names if n.startswith(("d_", "p2_", "fwhm", "ellip", "psf_chi2", "dipole", "e2_", "e3_"))]
out["auc_matched_image_shape_only"] = A.oof_auc(X[use][:, [ix[n] for n in img]], y[use], g[use], w[use] / w[use].mean())
print(json.dumps(out, indent=1)); json.dump(out, open(os.path.join(HERE, "results", "adv22b.json"), "w"), indent=1)
