"""v16 rebuilt on scikit-learn only (HistGradientBoosting; no LightGBM, no CNN) so the website
can serve it with its existing dependencies.  Same 55 features, same nested leave-patches-out
protocol as v15/v16.
  python v16sk.py nested     # held-out evaluation -> results/v16sk/
  python v16sk.py final      # fit on everything -> results/v16sk/bundle.joblib"""
import json, os, sys, time
import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier as HGB
from sklearn.model_selection import GroupKFold
import common as C, v8, v9, v15 as V
RS = os.path.join(C.HERE, "results", "v16sk"); os.makedirs(RS, exist_ok=True)
WR, WG, WO = float(os.environ.get("WR", 10000)), 2.0, 1.0


S1 = dict(max_iter=int(os.environ.get("S1_IT", 600)), learning_rate=float(os.environ.get("S1_LR", 0.04)),
          max_leaf_nodes=int(os.environ.get("S1_LEAVES", 31)), min_samples_leaf=20, l2_regularization=1.0,
          max_features=0.8)


def s1():
    return HGB(random_state=C.SEED, **S1)


def s2(seed):
    return HGB(max_iter=300, learning_rate=0.03, max_leaf_nodes=7, min_samples_leaf=10, l2_regularization=3.0,
               max_features=0.8, random_state=seed)


def judge_X(A, pg, idx):
    return V.s2_inputs(A, pg, None, idx, False)


def nested():
    A = V.load(); y = A["y"].astype(int); S = ~A["is_real_sky"]; R = A["is_real_sky"]; X = V.feats(A)
    fields = np.array(sorted(set(A["field"]))); outer = list(GroupKFold(v9.K_OUT).split(fields, groups=fields))
    p_in = np.zeros((len(outer), len(y))); p_out = np.zeros(len(y)); t0 = time.time()
    for oi, (tri, tei) in enumerate(outer):
        trf = fields[tri]; te = np.where(np.isin(A["field"], fields[tei]))[0]
        for itr, ite in GroupKFold(v9.K_IN).split(trf, groups=trf):
            a = S & np.isin(A["field"], trf[itr]); b = np.where(np.isin(A["field"], trf[ite]))[0]
            p_in[oi, b] = s1().fit(X[a], y[a]).predict_proba(X[b])[:, 1]
        a = S & np.isin(A["field"], trf)
        p_out[te] = s1().fit(X[a], y[a]).predict_proba(X[te])[:, 1]
        print(f"stage1 outer {oi + 1}/{len(outer)} ({time.time() - t0:.0f}s)", flush=True)
    otest = np.array([np.isin(A["field"], fields[tei]) for _, tei in outer])
    np.savez(os.path.join(RS, "stage1.npz"), p_in=p_in, p_out=p_out, outer_test=otest)
    p = np.zeros(len(y))
    for oi in range(len(outer)):
        te = otest[oi]; idx = np.where(~te)[0]; tidx = np.where(te)[0]
        w = np.where(R[idx], WR, np.where(np.isin(A["src"][idx], v9.GLITCH), WG, WO))
        Xtr = judge_X(A, p_in[oi], idx); Xte = judge_X(A, p_out, tidx)
        p[tidx] = np.mean([s2(s).fit(Xtr, y[idx], sample_weight=w).predict_proba(Xte)[:, 1] for s in (1, 2, 3, 4, 5)], 0)
    np.save(os.path.join(RS, "nested.npy"), p)
    r = v8.evaluate(A, p, f"v16sk nested S1={S1} WR={WR:g}"); v8.show(r); json.dump(r, open(os.path.join(RS, "nested.json"), "w"), indent=1)


def final():
    import joblib
    A = V.load(); y = A["y"].astype(int); S = ~A["is_real_sky"]; R = A["is_real_sky"]; X = V.feats(A)
    z = np.load(os.path.join(RS, "stage1.npz"))
    m1 = s1().fit(X[S], y[S])
    idx = np.arange(len(y)); w = np.where(R, WR, np.where(np.isin(A["src"], v9.GLITCH), WG, WO))
    Xj = judge_X(A, z["p_out"], idx)
    judges = [s2(s).fit(Xj, y, sample_weight=w) for s in (1, 2, 3, 4, 5)]
    joblib.dump({"stage1": m1, "judges": judges, "n_features": X.shape[1], "n_judge": Xj.shape[1]},
                os.path.join(RS, "bundle.joblib"), compress=3)
    print("saved", os.path.join(RS, "bundle.joblib"), X.shape, Xj.shape)


if __name__ == "__main__":
    {"nested": nested, "final": final}[sys.argv[1]]()
