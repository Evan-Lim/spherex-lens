"""v18 vs cand26 vs cand27 on the SAME fields (test22), each model at its own training-chosen cut and at v18's
steady-flag count.  Each candidate is read with the snapshot it was trained on (row order)."""
import os as _os, sys as _sys; _sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))  # run from experiments/: modules and data live in train21/
import json, os, sys, importlib
import numpy as np
from sklearn.metrics import roc_auc_score
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))   # experiments/ -> train21/; sys.path.insert(0, HERE)
T22 = set(json.load(open(os.path.join(HERE, "test22.json")))["test"])
out = {}
for tag, snap in (("cand26", "snap26"), ("cand27", "snap27")):
    os.environ["T22_OUT"] = f"{snap}/out"; os.environ["T22_VERDICTS"] = f"{snap}/verdicts.json"; os.environ["BALANCE"] = "1"
    for m in ("train22", "train21"):
        sys.modules.pop(m, None)
    import train22 as T2
    R, nreal, _ = T2.load(); q = np.load(os.path.join(HERE, "results", f"{tag}_test.npy"))
    cut = json.load(open(os.path.join(HERE, "results", f"{tag}.json")))["final"]["cut"]
    src = np.array([r["src"] for r in R]); y = np.array([r["y"] for r in R]); lab = np.array([r["label"] for r in R])
    g = np.array([r["group"] for r in R]); te = np.isin(g, list(T22)) & np.array([r["test"] for r in R])
    rmk = np.array([T2.redmask(r) for r in R]); p18 = np.array([np.nan if r["p18"] is None else r["p18"] for r in R], float)
    real = te & (src == "real"); cat = real & (y == 1) & (lab == "changed_real"); neg = real & (y == 0)
    unc = te & np.isin(lab, ["uncat", "uncat_confirmed"])
    ff = [f for f in nreal if f in T22]
    cs = np.round(np.arange(0.02, 0.99, 0.005), 3)
    a = T2.stars(R, p18, .5, neg)[0]; cm = min(cs, key=lambda c: abs(T2.stars(R, q, c, neg)[0] - a))
    m = real & ((y == 0) | (lab == "changed_real"))
    for name, p, c in (("v18", p18, 0.5), (tag, q, cut)):
        if name == "v18" and "v18" in out:
            continue
        out[name] = dict(cut=c, catalogued=T2.stars(R, p, c, cat), normal=T2.stars(R, p, c, cat & ~rmk),
                         uncat=T2.stars(R, p, c, unc), steady_flagged=T2.stars(R, p, c, neg),
                         fakes_per_field=round(T2.fpf(R, p, c, nreal, ff), 2),
                         auc=round(float(roc_auc_score(y[m], np.nan_to_num(p[m]))), 3))
    out[tag]["catalogued_at_v18_flags"] = T2.stars(R, q, cm, cat); out[tag]["normal_at_v18_flags"] = T2.stars(R, q, cm, cat & ~rmk)
for k, v in out.items():
    print(k, v)
