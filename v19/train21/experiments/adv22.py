"""S2 check: do planted changes look like real ones?  A model is trained to tell planted rows from real catalogued changes
(training fields only, GroupKFold by field, the model's own inputs).  AUC near 0.5 = plants look real; AUC > 0.8 = they look
different and teach the model something unreal.  Also: single-input AUCs (which inputs give the plants away), and the same
test with brightness matched (real changes are mostly bright red giants; plants were spread over G 11-19 on purpose)."""
import os as _os, sys as _sys; _sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))  # run from experiments/: modules and data live in train21/
import json, os, sys
import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import roc_auc_score
from sklearn.model_selection import GroupKFold

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))   # experiments/ -> train21/; sys.path.insert(0, HERE)
import train22 as T2                                      # noqa: E402
B = T2.B


def oof_auc(X, y, g, w=None):
    q = np.zeros(len(y))
    for tr, te in GroupKFold(6).split(X, y, g):
        m = HistGradientBoostingClassifier(max_iter=200, learning_rate=0.08, max_leaf_nodes=31, random_state=0)
        m.fit(X[tr], y[tr], sample_weight=None if w is None else w[tr])
        q[te] = m.predict_proba(X[te])[:, 1]
    return float(roc_auc_score(y, q, sample_weight=w))


def main():
    R, _, _ = T2.load()
    keep = [r for r in R if not r["test"] and ((r["src"] == "planted") or (r["src"] == "real" and r["y"] == 1))]
    X = np.array([r["x"] for r in keep], np.float32); y = np.array([r["src"] == "planted" for r in keep], int)
    g = np.array([r["group"] for r in keep]); names = [B.NAMES[i] for i in B.USED]
    out = dict(n_planted=int(y.sum()), n_real_changed=int((1 - y).sum()), auc_all=oof_auc(X, y, g))
    single = []
    for j, n in enumerate(names):
        x = np.nan_to_num(X[:, j], nan=-999)
        if np.ptp(x) == 0:
            continue
        a = roc_auc_score(y, x); single.append((n, round(float(max(a, 1 - a)), 3)))
    out["top_single"] = sorted(single, key=lambda t: -t[1])[:12]
    # brightness-matched: weight rows so planted and real have the same SNR distribution (10 SNR bins)
    snr = np.array([r["snr"] or 0 for r in keep], float)
    bins = np.quantile(snr, np.linspace(0, 1, 11)); b = np.clip(np.searchsorted(bins, snr, side="right") - 1, 0, 9)
    w = np.ones(len(y))
    for k in range(10):
        for c in (0, 1):
            m = (b == k) & (y == c)
            if m.sum():
                w[m] = ((b == k).sum() / 2) / m.sum()
    out["auc_snr_matched"] = oof_auc(X, y, g, w)
    print(json.dumps(out, indent=1))
    json.dump(out, open(os.path.join(HERE, "results", "adv22.json"), "w"), indent=1)


if __name__ == "__main__":
    main()
