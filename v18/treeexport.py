"""M6: export LightGBM binary classifiers to plain NumPy arrays and evaluate without LightGBM
(the website runs v16 this way, so v18 must too). Handles numerical splits, NaN routing
(missing_type None/NaN/Zero, default_left) and the '<=' decision type LightGBM uses.
  export(model) -> dict of arrays ; predict_raw(arrs, X) ; predict_proba(arrs, X)"""
import numpy as np


def export(model):
    b = model.booster_ if hasattr(model, "booster_") else model
    d = b.dump_model()
    feat, thr, left, right, dleft, mtype, leafv, is_leaf, roots = [], [], [], [], [], [], [], [], []

    def walk(node):
        i = len(feat)
        feat.append(-1); thr.append(0.0); left.append(-1); right.append(-1); dleft.append(True); mtype.append(0)
        leafv.append(0.0); is_leaf.append(False)
        if "leaf_value" in node and "split_feature" not in node:
            is_leaf[i] = True; leafv[i] = float(node["leaf_value"]); return i
        if node.get("decision_type", "<=") != "<=":
            raise ValueError("categorical splits not supported")
        feat[i] = int(node["split_feature"]); thr[i] = float(node["threshold"])
        dleft[i] = bool(node.get("default_left", True))
        mtype[i] = {"None": 0, "Zero": 1, "NaN": 2}[node.get("missing_type", "None")]
        l = walk(node["left_child"]); r = walk(node["right_child"])
        left[i] = l; right[i] = r
        return i

    for t in d["tree_info"]:
        roots.append(walk(t["tree_structure"]))
    return {"feat": np.array(feat, np.int32), "thr": np.array(thr, np.float64), "left": np.array(left, np.int32),
            "right": np.array(right, np.int32), "dleft": np.array(dleft, bool), "mtype": np.array(mtype, np.int8),
            "leaf": np.array(leafv, np.float64), "is_leaf": np.array(is_leaf, bool), "roots": np.array(roots, np.int32),
            "n_features": int(d["max_feature_idx"] + 1)}


def predict_raw(a, X):
    X = np.asarray(X, np.float64); n = len(X); out = np.zeros(n)
    for r in a["roots"]:
        node = np.full(n, r, np.int32)
        active = ~a["is_leaf"][node]
        while active.any():
            idx = np.where(active)[0]; nd = node[idx]
            v = X[idx, a["feat"][nd]]
            mt = a["mtype"][nd]; isnan = np.isnan(v)
            # LightGBM: missing_type NaN -> NaN uses default; Zero -> 0 (and NaN, treated as 0) uses default;
            # None -> NaN is converted to 0 then compared.
            v0 = np.where(isnan, 0.0, v)
            use_default = ((mt == 2) & isnan) | ((mt == 1) & (np.abs(v0) <= 1e-35))
            go_left = np.where(use_default, a["dleft"][nd], v0 <= a["thr"][nd])
            node[idx] = np.where(go_left, a["left"][nd], a["right"][nd])
            active[idx] = ~a["is_leaf"][node[idx]]
        out += a["leaf"][node]
    return out


def predict_proba(a, X):
    return 1.0 / (1.0 + np.exp(-predict_raw(a, X)))


if __name__ == "__main__":
    # parity test on a saved v17 model's expert + judge against LightGBM itself
    import sys, joblib
    sys.path.insert(0, r"C:/Users/User/spherex-ml/v17")
    import v17a as V, score_ast7 as S
    M = joblib.load(r"C:/Users/User/spherex-ml/v17/models/v17a_noM2_final.joblib")
    A = V.add_stamp_feats(S.load()); F, names = V.block(A)
    worst = 0.0
    for e, m in M["experts"].items():
        a = export(m); p_np = predict_proba(a, F); p_lgb = m.predict_proba(F)[:, 1]
        worst = max(worst, float(np.max(np.abs(p_np - p_lgb)))); print(f"expert {e}: max |diff| = {np.max(np.abs(p_np - p_lgb)):.2e}")
    P = {e: M["experts"][e].predict_proba(F)[:, 1] for e in M["experts"]}
    Xs = V.s2_inputs(F, names, P, np.arange(len(F)))
    for j, m in enumerate(M["judges"]):
        a = export(m); d = np.max(np.abs(predict_proba(a, Xs) - m.predict_proba(Xs)[:, 1])); worst = max(worst, float(d))
    print(f"judges: worst max |diff| = {worst:.2e} over {len(F)} rows"); assert worst < 1e-6, "PARITY FAILED"
    print("PARITY OK")
