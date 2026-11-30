"""Export the v18 co-add model (v17/models/v18_var.joblib: 3 experts + 5 judges, LightGBM) to the website's
NumPy tree format (spherexlens/ml/v16.py forest_proba: per tree rows [feat, thr, dleft, miss, left, right, val, leaf],
root = row 0), plus a parity fixture for tests/test_ml_v18.py.
  python export_v18_site.py <worktree>"""
import glob, os, sys
import numpy as np, joblib

WT = sys.argv[1]
sys.path.insert(0, r"C:/Users/User/spherex-ml/v17"); sys.path.insert(0, WT)
import v17a as V
from spherexlens.ml import v16 as SITE

VERSION = "rb-v18-2026.11.25"


def tree_arrays(model):
    out = []
    for t in model.booster_.dump_model()["tree_info"]:
        rows = []

        def walk(nd):
            i = len(rows); rows.append(None)
            if "split_feature" not in nd:
                rows[i] = [0, 0.0, 0, 0, 0, 0, float(nd["leaf_value"]), 1]; return i
            if nd.get("decision_type", "<=") != "<=": raise ValueError("categorical split")
            l = walk(nd["left_child"]); r = walk(nd["right_child"])
            rows[i] = [int(nd["split_feature"]), float(nd["threshold"]), int(bool(nd.get("default_left", True))),
                       {"None": 0, "Zero": 1, "NaN": 2}[nd.get("missing_type", "None")], l, r, 0.0, 0]
            return i
        walk(t["tree_structure"]); out.append(np.array(rows, np.float64))
    return out


def main():
    M = joblib.load(r"C:/Users/User/spherex-ml/v17/models/v18_var.joblib")
    names = M["feature_names"]; order = sorted(M["experts"])
    bundle = {"kind": "v18", "version": VERSION, "feature_names": names, "expert_order": order,
              "experts": {e: tree_arrays(M["experts"][e]) for e in order},
              "judges": [tree_arrays(j) for j in M["judges"]],
              "tiers": {"candidate": 0.5, "review": 0.2},
              "note": "co-add model (multi-detector epoch stacks, as the website builds them). Trained on realexam8 "
                      "(281 changed / 342 not, star-weighted) + co-add simulations; leave-patches-out: AUC 0.989 variables, "
                      "61/65 real-sky asteroids with 0/76 steady flagged, 3.3% simulated glitches passed."}
    # parity data: realexam8 rows (labelled + some unlabelled), features exactly as training built them
    A = V.load_real(type("a", (), {"real_dir": r"C:/Users/User/spherex-ml/v18/track4/realexam8", "quiet_neg": True, "star_weight": False})())
    rng = np.random.default_rng(0); idx = rng.choice(len(A["y"]), 60, replace=False)
    S = {k: v[idx] for k, v in A.items()}
    S = V.add_stamp_feats(S); F, fn = V.block(S); assert fn == names
    P = {e: M["experts"][e].predict_proba(F)[:, 1] for e in order}
    Xs = V.s2_inputs(F, names, P, np.arange(len(F)))
    p_lgb = np.mean([j.predict_proba(Xs)[:, 1] for j in M["judges"]], 0)
    # judge-input medians for the explain() reasons (on all labelled real rows)
    A2 = {k: v[A["y"] >= 0] for k, v in A.items()}; A2 = V.add_stamp_feats(A2); F2, _ = V.block(A2)
    P2 = {e: M["experts"][e].predict_proba(F2)[:, 1] for e in order}
    bundle["medians"] = np.nanmedian(V.s2_inputs(F2, names, P2, np.arange(len(F2))), 0).tolist()
    # check the exported arrays reproduce LightGBM exactly
    pe = {e: SITE.forest_proba(bundle["experts"][e], F) for e in order}
    Xn = np.column_stack([V.logit(pe[e])[:, None] for e in order] + [F]).astype(np.float32)
    p_np = np.mean([SITE.forest_proba(t, Xn) for t in bundle["judges"]], 0)
    d = float(np.max(np.abs(p_np - p_lgb))); print("export parity max |diff|:", d); assert d < 1e-6
    os.makedirs(os.path.join(WT, "ml", "models"), exist_ok=True)
    joblib.dump(bundle, os.path.join(WT, "ml", "models", f"real_bogus-{VERSION}.joblib"), compress=3)
    np.savez_compressed(os.path.join(WT, "tests", "fixtures", "ml_v18_parity.npz"),
                        X=S["X"], stamps=S["stamps"], CF=S["CF"], COL=S["COL"], F=F, p=p_lgb)
    print("saved bundle + fixture;", len(F), "rows;", F.shape[1], "features")


if __name__ == "__main__":
    main()
