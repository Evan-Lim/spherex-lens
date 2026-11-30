"""Adversarial validation: can LightGBM tell sim8_single rows from REAL astexam8 rows?  GroupKFold by frame pair.
Features: the v17 production block (v17a.block: 16 X + stamp-derived DER/PH/P2 + CF + COL + missing flags) plus the
3 split-blob pair features.  Gate: AUC <= 0.75.
    python adv5.py [sim_glob] -> logs/adv5.json"""
import glob
import json
import os
import sys

import numpy as np

import t5
sys.path.insert(0, os.path.join(t5.ROOT, "v17"))
import v17a as V          # noqa: E402
import lightgbm as lgb    # noqa: E402
from sklearn.model_selection import GroupKFold   # noqa: E402
from sklearn.metrics import roc_auc_score        # noqa: E402

KEYS = ("X", "stamps", "y", "kind", "src", "extra", "CF", "COL", "pair_feats")


def load(pattern, real):
    parts = []
    for p in sorted(glob.glob(pattern)):
        if p.endswith("_inj.json"):
            continue
        z = np.load(p, allow_pickle=False)
        n = len(z["y"])
        if n == 0:
            continue
        q = {k: z[k] for k in KEYS}
        q["group"] = np.array([str(z["group"])] * n)
        q["det"] = z["detector"] if "detector" in z.files else np.full(n, int(str(z["band"])[-1]), np.int8)
        q["gtype"] = z["glitch_type"] if "glitch_type" in z.files else np.array([""] * n)
        q["grule"] = z["glitch_rule"] if "glitch_rule" in z.files else np.array([""] * n)
        q["field"] = np.array([os.path.basename(p)[:-4]] * n)
        parts.append(q)
    A = {k: np.concatenate([q[k] for q in parts]) for k in parts[0]}
    A["is_sim"] = np.zeros(len(A["y"]), int) + (0 if real else 1)
    return A


def cat(A, B):
    return {k: np.concatenate([A[k], B[k]]) for k in A if k in B}


def run(A, tag, seed=0):
    A = V.add_stamp_feats(A)
    F, names = V.block(A)
    F = np.column_stack([F, A["pair_feats"]]); names = names + ["pair_sep_arcsec", "pair_snr_ratio", "pair_n_opposite_60"]
    y = A["is_sim"]; g = A["group"]
    oof = np.zeros(len(y)); imp = np.zeros(len(names))
    gkf = GroupKFold(5)
    # balance classes by weight
    w = np.where(y == 1, 0.5 / max(y.mean(), 1e-9), 0.5 / max(1 - y.mean(), 1e-9))
    for tr, te in gkf.split(F, y, g):
        m = lgb.LGBMClassifier(n_estimators=300, learning_rate=0.05, num_leaves=15, min_child_samples=20, subsample=0.8,
                               subsample_freq=1, colsample_bytree=0.8, random_state=seed, verbose=-1, n_jobs=4)
        m.fit(F[tr], y[tr], sample_weight=w[tr])
        oof[te] = m.predict_proba(F[te])[:, 1]
        imp += m.booster_.feature_importance("gain")
    auc = roc_auc_score(y, oof)
    order = np.argsort(-imp)[:12]
    ks = {}
    for j in order:
        a, b = F[y == 1, j], F[y == 0, j]
        a, b = a[np.isfinite(a)], b[np.isfinite(b)]
        if len(a) > 5 and len(b) > 5:
            x = np.sort(np.r_[a, b])
            ks[names[j]] = round(float(np.max(np.abs(np.searchsorted(np.sort(a), x, "right") / len(a) - np.searchsorted(np.sort(b), x, "right") / len(b)))), 3)
    top = [(names[j], round(float(imp[j] / imp.sum()), 3), ks.get(names[j]),
            [round(float(np.nanmedian(F[y == 1, j])), 3), round(float(np.nanmedian(F[y == 0, j])), 3)]) for j in order]
    print(f"{tag}: n_sim {int(y.sum())} n_real {int((1 - y).sum())} AUC {auc:.3f}", flush=True)
    for t in top[:8]:
        print("   ", t, flush=True)
    return {"auc": round(float(auc), 4), "n_sim": int(y.sum()), "n_real": int((1 - y).sum()),
            "top_features": [{"name": t[0], "gain_share": t[1], "ks": t[2], "median_sim_real": t[3]} for t in top]}


def main():
    simpat = sys.argv[1] if len(sys.argv) > 1 else os.path.join(t5.HERE, "sim8_single", "*.npz")
    S = load(simpat, False)
    R = load(os.path.join(t5.HERE, "astexam8", "*.npz"), True)
    S = {k: v[S["y"] >= 0] for k, v in S.items()}
    out = {}
    out["sim_vs_all_real"] = run(cat(S, R), "sim vs all real astexam8 rows")
    Rl = {k: v[R["y"] >= 0] for k, v in R.items()}
    out["sim_vs_labelled_real"] = run(cat(S, Rl), "sim vs labelled real rows (asteroid/steady/glitch)")
    sa = {k: v[S["y"] == 1] for k, v in S.items()}; ra = {k: v[R["y"] == 1] for k, v in R.items()}
    out["sim_ast_vs_real_ast"] = run(cat(sa, ra), "sim asteroids vs real asteroids")
    sg = {k: v[S["y"] == 0] for k, v in S.items()}; rg = {k: v[R["src"] == 50] for k, v in R.items()}
    out["sim_glitch_vs_real_glitch"] = run(cat(sg, rg), "sim glitches vs real glitches")
    rb = {k: v[(R["src"] == 50) & (R["grule"] == "b")] for k, v in R.items()}
    out["sim_glitch_vs_real_glitch_rule_b_only"] = run(cat(sg, rb), "sim glitches vs real bright-star-residual glitches (rule b only)")
    sl = {k: v[S["y"] >= 0] for k, v in S.items()}
    rl = {k: v[(R["y"] == 1) | (R["src"] == 50)] for k, v in R.items()}
    out["sim_vs_real_same_classes"] = run(cat(sl, rl), "sim (asteroid+glitch) vs real (asteroid+glitch)")
    t5.jdump(out, os.path.join(t5.LOGS, "adv5.json"))


if __name__ == "__main__":
    main()
