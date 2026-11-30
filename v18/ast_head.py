"""v18 asteroid/glitch head (single-exposure mover mode), trained for the first time on REAL asteroids.
Data: Track 5 astexam8 (1,254 asteroids, 6,993 steady, high-confidence real glitches) + sim8_single.
Validation: GroupKFold(5) by sky_group (sibling detectors share sky), every metric out-of-fold.
Compared variants: v17 asteroid head as-is | v18 real-only | v18 real + single-exposure sims.
Thresholds (two tiers, cross-fitted by group): public = steady FA <= 0.1%, review = steady FA <= 1%.
  python ast_head.py"""
import glob, json, os, sys
import numpy as np, joblib, lightgbm as lgb
from sklearn.model_selection import GroupKFold
from sklearn.metrics import roc_auc_score
sys.path.insert(0, r"C:/Users/User/spherex-ml/v17")
import v17a as V, score_ast7 as S7

T5 = r"C:/Users/User/spherex-ml/v18/track5"
OUT = os.path.dirname(os.path.abspath(__file__))
HI_TYPES = {"overflow", "bloom", "streak", "cold", "snowball", "bright_star_residual"}
KEYS = ("X", "stamps", "y", "kind", "src", "extra", "CF", "COL")


def load(d, sim=False, f2g=None):
    P = []
    for p in sorted(glob.glob(os.path.join(T5, d, "*.npz"))):
        z = np.load(p, allow_pickle=True); n = len(z["y"])
        if n == 0: continue
        q = {k: z[k] for k in KEYS}
        q["pair"] = z["pair_feats"].astype(np.float32); q["det"] = z["detector"].astype(int); q["vmag"] = z["vmag"]
        name = os.path.basename(p)[:-4]
        if sim:
            g = (f2g or {}).get(str(z["host_field"]), "sim_" + str(z["group"]))
            q["gtype"] = np.array([""] * n); q["gconf"] = np.array([""] * n); q["grule"] = np.array([""] * n)
        else:
            g = str(z["sky_group"]); q["gtype"] = z["glitch_type"]; q["gconf"] = z["glitch_conf"]; q["grule"] = z["glitch_rule"]
        q["grp"] = np.array([g] * n); q["field"] = np.array([name] * n); q["sim"] = np.full(n, sim)
        P.append(q)
    return {k: np.concatenate([q[k] for q in P]) for k in P[0]}


def features(A):
    A = V.add_stamp_feats(A); F, names = V.block(A)
    det = np.stack([(A["det"] == d).astype(np.float32) for d in range(1, 7)], 1)          # E1
    F2 = np.column_stack([F, A["pair"], det]).astype(np.float32)                           # E3
    return F, names, F2, names + ["pair0", "pair1", "pair2"] + [f"det_D{d}" for d in range(1, 7)]


def model(seed=1):
    return lgb.LGBMClassifier(verbose=-1, random_state=seed, n_estimators=600, learning_rate=0.03, num_leaves=31,
                              min_child_samples=30, subsample=0.8, subsample_freq=1, colsample_bytree=0.8,
                              reg_lambda=2.0, n_jobs=8)


def main():
    R = load("astexam8")
    f2g = dict(zip(R["field"], R["grp"]))
    Sm = load("sim8_single", sim=True, f2g=f2g)
    y = R["y"].astype(int); src = R["src"]
    hi_glitch = (src == 50) & (np.isin(R["gtype"], list(HI_TYPES)) | np.char.find(R["grule"].astype(str), "b").__ge__(0))
    lab = (src == 20) | (src == 26) | hi_glitch                       # train/eval rows; low-confidence glitches excluded
    unl = ~lab & (y < 0)
    F1, names1, F2, names2 = features(dict(R))
    _, _, S2, _ = features(dict(Sm))
    g = R["grp"]; gu = np.unique(g[lab])
    yl = np.where(src == 20, 1, 0)
    out = {"n": {"asteroids": int((src == 20).sum()), "steady": int((src == 26).sum()), "hi_glitch": int(hi_glitch.sum()),
                 "sim": int(len(Sm["y"])), "groups": int(len(gu))}}
    P = {}
    # (a) v17 asteroid head as-is
    M17 = joblib.load(r"C:/Users/User/spherex-ml/v17/models/v17a_noM2_final.joblib")
    P["v17"] = S7.score(M17, F1, names1)
    # (b)/(c) v18 out-of-fold
    unl_neg = (src == 25) | ((src == 50) & ~hi_glitch)              # checked (partner-epoch), no known asteroid
    trainable = lab | unl_neg
    for tag, use_sim, w_unl in (("v18_real", False, 0.0), ("v18_real+sim", True, 0.0),
                                 ("v18_real+unlneg", False, 0.3), ("v18_real+sim+unlneg", True, 0.3)):
        p = np.full(len(y), np.nan)
        for tr, te in GroupKFold(5).split(gu, groups=gu):
            trm = (lab | (unl_neg if w_unl > 0 else np.zeros_like(lab))) & np.isin(g, gu[tr]); tem = np.isin(g, gu[te])
            Xtr, ytr = F2[trm], yl[trm]
            w = np.where(unl_neg[trm], w_unl, 1.0)
            if use_sim:
                sm = np.isin(Sm["grp"], gu[tr]) | ~np.isin(Sm["grp"], gu)       # sims hosted in test groups are left out
                Xtr = np.vstack([Xtr, S2[sm]]); ytr = np.r_[ytr, Sm["y"][sm].astype(int)]; w = np.r_[w, np.full(sm.sum(), 0.5)]
            pos = ytr == 1; w[pos] *= (~pos).sum() / max(pos.sum(), 1) * 0.5        # partial class balance
            p[tem] = model().fit(Xtr, ytr, sample_weight=w).predict_proba(F2[tem])[:, 1]
        P[tag] = p
    np.savez(os.path.join(OUT, "ast_head_oof.npz"), **P, y=yl, src=src, lab=lab, hi=hi_glitch, grp=g,
             gtype=R["gtype"], grule=R["grule"], det=R["det"], vmag=R["vmag"], field=R["field"])
    ast = src == 20; st = src == 26
    for tag, p in P.items():
        r = {"auc_ast_vs_steady+glitch": roc_auc_score(yl[lab], p[lab]),
             "auc_ast_vs_glitch": roc_auc_score(yl[ast | hi_glitch], p[ast | hi_glitch])}
        for tier, fa in (("public", 0.001), ("review", 0.01)):
            hit = np.zeros(len(y), bool); thr_used = []
            for tr, te in GroupKFold(5).split(gu, groups=gu):
                mtr = np.isin(g, gu[tr]); mte = np.isin(g, gu[te])
                t = float(np.quantile(p[mtr & st], 1 - fa)); thr_used.append(t); hit[mte] = p[mte] >= t
            r[tier] = {"thr_range": [round(min(thr_used), 3), round(max(thr_used), 3)],
                       "asteroids": [int(hit[ast].sum()), int(ast.sum())], "steady_fa": [int(hit[st].sum()), int(st.sum())],
                       "hi_glitch_pass": [int(hit[hi_glitch].sum()), int(hi_glitch.sum())],
                       "rule_b_glitch_pass": [int(hit[hi_glitch & (np.char.find(R['grule'].astype(str), 'b') >= 0)].sum()),
                                              int((hi_glitch & (np.char.find(R['grule'].astype(str), 'b') >= 0)).sum())],
                       "unlabelled_flags_per_field": round(float(hit[unl].sum()) / len(np.unique(R["field"])), 3),
                       "asteroid_share_of_flags": round(float(hit[ast].sum()) / max(1, int(hit[ast | unl | hi_glitch | st].sum())), 3),
                       "per_detector": {f"D{d}": [int(hit[ast & (R['det'] == d)].sum()), int((ast & (R['det'] == d)).sum())] for d in range(1, 7)},
                       "per_V": {f"{lo}-{hi}": [int(hit[ast & (R['vmag'] >= lo) & (R['vmag'] < hi)].sum()),
                                                 int((ast & (R['vmag'] >= lo) & (R['vmag'] < hi)).sum())] for lo, hi in ((0, 16), (16, 17), (17, 18), (18, 19.5))}}
        out[tag] = r
        print(tag, "share", r["public"]["asteroid_share_of_flags"], r["review"]["asteroid_share_of_flags"], "unl/field", r["public"]["unlabelled_flags_per_field"], r["review"]["unlabelled_flags_per_field"], json.dumps({k: (round(v, 4) if isinstance(v, float) else v) for k, v in r.items() if k.startswith("auc")}),
              "| public", r["public"]["asteroids"], "steady", r["public"]["steady_fa"], "glitch", r["public"]["hi_glitch_pass"],
              "| review", r["review"]["asteroids"], "steady", r["review"]["steady_fa"], "glitch", r["review"]["hi_glitch_pass"], flush=True)
    json.dump(out, open(os.path.join(OUT, "RESULTS_ast_head.json"), "w"), indent=1)
    # final v18 asteroid model on all labelled real rows + sims, exported to NumPy as well
    tm = lab | unl_neg
    Xall = np.vstack([F2[tm], S2]); yall = np.r_[yl[tm], Sm["y"].astype(int)]
    w = np.r_[np.where(unl_neg[tm], 0.3, 1.0), np.full(len(S2), 0.5)]; pos = yall == 1; w[pos] *= (~pos).sum() / pos.sum() * 0.5
    final = model().fit(Xall, yall, sample_weight=w)
    import treeexport as TE
    joblib.dump({"model": final, "numpy_trees": TE.export(final), "feature_names": names2, "hi_glitch_types": sorted(HI_TYPES)},
                os.path.join(OUT, "models_v18_ast.joblib"), compress=3)
    print("saved final asteroid head", flush=True)


if __name__ == "__main__":
    main()
