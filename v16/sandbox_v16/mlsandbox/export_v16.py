"""Fit the final v16 (LightGBM trees, no CNN) on everything and export it as plain arrays that
the website evaluates with NumPy (spherexlens/ml/v16.py) -- no LightGBM needed at serve time."""
import os, sys, numpy as np, joblib
import v8, v9, v15 as V
WR = 3000.0
OUT = sys.argv[1]


def flatten(booster):
    trees = []
    for t in booster.dump_model()["tree_info"]:
        nodes = []          # rows: feature, threshold, default_left, missing(0 none,1 zero,2 nan), left, right, value, is_leaf
        def walk(n):
            i = len(nodes); nodes.append(None)
            if "leaf_value" in n:
                nodes[i] = (-1, 0.0, 0, 0, -1, -1, float(n["leaf_value"]), 1); return i
            assert n["decision_type"] == "<=", n["decision_type"]
            miss = {"None": 0, "Zero": 1, "NaN": 2}[n["missing_type"]]
            l = walk(n["left_child"]); r = walk(n["right_child"])
            nodes[i] = (int(n["split_feature"]), float(n["threshold"]), int(bool(n["default_left"])), miss, l, r, 0.0, 0)
            return i
        walk(t["tree_structure"]); trees.append(np.array(nodes, float))
    return trees


A = V.load(); y = A["y"].astype(int); S = ~A["is_real_sky"]; R = A["is_real_sky"]; X = V.feats(A)
z = np.load(os.path.join(V.RS, "stage1.npz"))
m1 = v8.s1_model().fit(X[S], y[S])
idx = np.arange(len(y)); w = np.where(R, WR, np.where(np.isin(A["src"], v9.GLITCH), 2.0, 1.0))
Xj = V.s2_inputs(A, z["p_out_g"], z["p_out_c"], idx, False)
judges = []
for s in (1, 2, 3, 4, 5):
    m = v8.s2_model(7); m.set_params(n_estimators=300, random_state=s); judges.append(m.fit(Xj, y, sample_weight=w))
bundle = {"kind": "v16", "version": "rb-v16-2026.11.15", "n_features": int(X.shape[1]), "n_judge": int(Xj.shape[1]),
          "stage1": flatten(m1.booster_), "judges": [flatten(m.booster_) for m in judges],
          "judge_weights": {"real_sky": WR, "glitch": 2.0, "other_sim": 1.0},
          "medians": np.nanmedian(Xj, 0).astype(float).tolist()}
joblib.dump(bundle, OUT, compress=3)
# parity check against LightGBM itself
sys.path.insert(0, r"C:\Users\User\spherex-lens")
import importlib.util
spec = importlib.util.spec_from_file_location("v16serve", r"C:\Users\User\spherex-lens\spherexlens\ml\v16.py")
mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
rng = np.random.default_rng(0); sel = rng.choice(len(y), 3000, replace=False)
p_lgb = m1.predict_proba(X[sel])[:, 1]; p_np = mod.forest_proba(bundle["stage1"], X[sel])
pj_lgb = np.mean([m.predict_proba(Xj[sel])[:, 1] for m in judges], 0); pj_np = np.mean([mod.forest_proba(t, Xj[sel]) for t in bundle["judges"]], 0)
print("parity stage1 max |diff|", float(np.abs(p_lgb - p_np).max()), " judge max |diff|", float(np.abs(pj_lgb - pj_np).max()))
print("saved", OUT, "size MB", round(os.path.getsize(OUT) / 1e6, 2))
