"""Score saved models on Track 3's astexam7 (845 new ecliptic fields, never used in training).
Metrics at 0.5: asteroid recall overall / by V bin / by S/N, steady false alarms, ECE; Wilson and
frame-pair-bootstrap 95% ranges; asteroid-specific Platt calibration cross-fitted by frame pair (M5 per class).
  python score_ast7.py v16eq_final v17a_final v17b_final"""
import glob, json, os, sys
import numpy as np, joblib
from sklearn.model_selection import GroupKFold
from sklearn.linear_model import LogisticRegression
import v17a as V

T3 = r"C:/Users/User/spherex-ml/v17/track3/astexam7"


def load():
    parts = []
    for p in sorted(glob.glob(os.path.join(T3, "*.npz"))):
        z = np.load(p, allow_pickle=True); n = len(z["y"])
        if n == 0: continue
        q = {k: z[k] for k in ("X", "stamps", "y", "kind", "src", "extra", "CF", "COL", "vmag")}
        q["group"] = np.array([str(z["group"])] * n); q["field"] = np.array([os.path.basename(p)[:-4]] * n)
        parts.append(q)
    A = {k: np.concatenate([q[k] for q in parts]) for k in parts[0]}
    return {k: v[A["y"] >= 0] for k, v in A.items()}


def score(M, F, names):
    P = {e: M["experts"][e].predict_proba(F)[:, 1] for e in M["experts"]}
    Xs = V.s2_inputs(F, names, P, np.arange(len(F)))
    return np.mean([m.predict_proba(Xs)[:, 1] for m in M["judges"]], 0)


def main():
    A = V.add_stamp_feats(load()); F, names = V.block(A)
    y = A["y"].astype(int); g = A["group"]; snr = A["X"][:, 0]; vm = A["vmag"]
    ast = y == 1; st = y == 0
    out = {"n_asteroids": int(ast.sum()), "n_steady": int(st.sum()), "n_groups": int(len(set(g)))}
    for tag in sys.argv[1:]:
        M = joblib.load(os.path.join(V.OUT, "models", f"{tag}.joblib"))
        assert M["feature_names"] == names
        p = score(M, F, names); hit = p >= 0.5
        r = {}
        def rate(mask, name):
            k, n = int(hit[mask].sum()), int(mask.sum())
            r[name] = {"k": k, "n": n, "rate": k / n if n else None, "wilson": V.wilson(k, n),
                       "group_boot": V.boot_ci(g[mask], hit[mask].astype(float)) if n else None}
        rate(ast, "asteroids_caught"); rate(st, "steady_fa")
        for lo, hi in [(0, 17), (17, 18), (18, 19)]:
            rate(ast & (vm >= lo) & (vm < hi), f"asteroids_V{lo}-{hi}")
        for lo, hi in [(0, 10), (10, 25), (25, 1e9)]:
            rate(ast & (snr >= lo) & (snr < hi), f"asteroids_snr{lo}-{hi:g}")
        r["ece"] = V.ece(y, p)
        # per-class (asteroid) Platt calibration, cross-fitted by frame pair
        pc = np.zeros(len(y)); gu = np.unique(g)
        for tr, te in GroupKFold(5).split(gu, groups=gu):
            mtr = np.isin(g, gu[tr]); mte = np.isin(g, gu[te])
            lr = LogisticRegression().fit(V.logit(p[mtr])[:, None], y[mtr])
            pc[mte] = lr.predict_proba(V.logit(p[mte])[:, None])[:, 1]
        r["ece_platt_crossfit"] = V.ece(y, pc)
        np.save(os.path.join(V.OUT, "results", f"{tag}_astexam7.npy"), p)
        out[tag] = r
        print(tag, f"ast {r['asteroids_caught']['k']}/{r['asteroids_caught']['n']}",
              f"FA {r['steady_fa']['k']}/{r['steady_fa']['n']}", f"ECE {r['ece']:.3f} -> {r['ece_platt_crossfit']:.3f}", flush=True)
    json.dump(out, open(os.path.join(V.OUT, "results", "astexam7_scores.json"), "w"), indent=1)


if __name__ == "__main__":
    main()
