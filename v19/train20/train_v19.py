"""v19 real/bogus training on WEBSITE-MODE data (no simulated co-add-mode rows, no Track-4 strict-wavelength rows).

Data (all produced by the website's own code path, train20/out):
  real changes   a4_*.json  label changed_real                -> 1   (Track-4 labels, positional match)
  steady stars   a4_*.json  label steady / catalogued_quiet   -> 0
  fakes          c1_null_*.json  every detection (two halves of one visit: nothing changed)  -> 0
  planted        a2_*.json  recovered planted sources          -> 1   (synthetic; down-weighted)
Inputs: v18's 61 + v19's 11 (v19feat.NAMES).  Recipe = v18's: experts all / move / var -> 5-seed judge, nested
leave-groups-out CV (GroupKFold 6 outer x 3 inner; a group = one field or patch).  Reports every report target
out-of-fold, side by side with v18's stored score on the very same detections.

Usage (spherex-ml venv):  python train_v19.py [--no-x] [--tag NAME] [--save]
"""
import argparse, glob, json, os, sys
import numpy as np
import lightgbm as lgb
from sklearn.model_selection import GroupKFold
from sklearn.metrics import roc_auc_score

HERE = os.path.dirname(os.path.abspath(__file__)); OUT = os.path.join(HERE, "out")
X_NAMES = ["e1_dlnlam_max", "e1_dlnlam_mean", "e1_bprp", "e1_w1w2", "e1_pred",   # = v19feat.NAMES
           "e2_s_ring_mad", "e2_snr_over_ring", "e3_sep_over_fwhm", "e3_opposite_peak",
           "e4_bright_r_over_mask", "e4_bright_mag"]
WEB = {"CANDIDATE", "POSSIBLE_UNKNOWN_ASTEROID", "KNOWN_STATIC_CHANGED"}
SEEDS = (1, 2, 3, 4, 5)
W_PLANTED = 0.5          # total planted weight relative to total real-change weight


def arr(rows, key):
    return np.array([[np.nan if v is None else v for v in r[key]] for r in rows], np.float32)


def load():
    R = []
    for f in sorted(glob.glob(os.path.join(OUT, "a4_*.json"))):
        d = json.load(open(f))
        for r in d["rows"]:
            if r["label"] in ("changed_real", "steady", "catalogued_quiet") and "X" in r:
                R.append(dict(src="real", y=int(r["label"] == "changed_real"), group="P:" + d["patch"],
                              label=r["label"], star=r["star_uid"], kind=r["kind"], p18=r["p"], F=r["F"], X=r["X"],
                              cat=None, area=None))
    nreal = {}
    for f in sorted(glob.glob(os.path.join(OUT, "c1_null_*.json"))):
        d = json.load(open(f)); nreal[d["field"]] = len(d["realisations"])
        for r in d["rows"]:
            if "X" in r:
                R.append(dict(src="fake", y=0, group="F:" + d["field"], label="fake", star="", kind=r["kind"],
                              p18=r["p"], F=r["F"], X=r["X"], cat=r["cat"], area=r["area_scale"]))
    for f in sorted(glob.glob(os.path.join(OUT, "a2_*.json"))):
        d = json.load(open(f))
        for r in d["rows"]:
            R.append(dict(src="planted", y=1, group="F:" + d["field"], label=r["category"], star="", kind=r["kind"],
                          p18=r["p"], F=r["F"], X=r["X"], cat=None, area=None, true_s=r["true_s"]))
    return R, nreal


def weights(R):
    """Equal total weight per group within each source; planted total = W_PLANTED x real-change total."""
    w = np.ones(len(R), np.float32)
    src = np.array([r["src"] for r in R]); grp = np.array([r["group"] for r in R]); y = np.array([r["y"] for r in R])
    for s in ("real", "fake", "planted"):
        m = src == s
        for g in np.unique(grp[m]):
            k = m & (grp == g); w[k] = 1.0 / k.sum()
    tot_pos_real = w[(src == "real") & (y == 1)].sum()
    w[src == "planted"] *= W_PLANTED * tot_pos_real / max(w[src == "planted"].sum(), 1e-9)
    tot_neg = w[y == 0].sum(); tot_pos = w[y == 1].sum()
    w[y == 0] *= tot_pos / tot_neg                     # balanced classes overall
    return w


def lgbm(seed, n=400, leaves=15):
    return lgb.LGBMClassifier(n_estimators=n, num_leaves=leaves, learning_rate=0.03, min_child_samples=20,
                              subsample=0.8, subsample_freq=1, colsample_bytree=0.7, reg_lambda=1.0,
                              random_state=seed, verbose=-1)


def expert_masks(kinds):
    k = np.asarray(kinds)
    return {"all": np.ones(len(k), bool), "move": k == "dipole", "var": k != "dipole"}


def logit(p):
    p = np.clip(p, 1e-6, 1 - 1e-6); return np.log(p / (1 - p))


def fit_predict(Xtr, ytr, wtr, ktr, gtr, Xte, kte):
    """Experts (out-of-fold on train via inner CV) -> judge; returns test probabilities (mean of 5 judges)."""
    names = ["all", "move", "var"]
    mtr, mte = expert_masks(ktr), expert_masks(kte)
    Ltr = np.zeros((len(ytr), 3), np.float32); Lte = np.zeros((len(Xte), 3), np.float32)
    inner = GroupKFold(3)
    for j, n in enumerate(names):
        m = mtr[n]
        if m.sum() < 50 or len(np.unique(ytr[m])) < 2:
            m = mtr["all"]
        oof = np.full(len(ytr), np.nan, np.float32)
        for a, b in inner.split(Xtr, ytr, gtr):
            fa = a[m[a]]
            if len(np.unique(ytr[fa])) < 2:
                continue
            e = lgbm(11 + j).fit(Xtr[fa], ytr[fa], sample_weight=wtr[fa])
            oof[b] = e.predict_proba(Xtr[b])[:, 1]
        oof[np.isnan(oof)] = np.nanmean(oof)
        Ltr[:, j] = logit(oof)
        e = lgbm(11 + j).fit(Xtr[m], ytr[m], sample_weight=wtr[m])
        Lte[:, j] = logit(e.predict_proba(Xte)[:, 1])
    Jtr, Jte = np.column_stack([Ltr, Xtr]), np.column_stack([Lte, Xte])
    P = [lgbm(s, n=300, leaves=7).fit(Jtr, ytr, sample_weight=wtr).predict_proba(Jte)[:, 1] for s in SEEDS]
    return np.mean(P, axis=0)


def report(R, nreal, p, tag):
    src = np.array([r["src"] for r in R]); y = np.array([r["y"] for r in R]); p18 = np.array([np.nan if r["p18"] is None else r["p18"] for r in R], float)
    out = {"tag": tag}
    fake = src == "fake"; cat = np.array([r["cat"] for r in R]); area = np.array([r["area"] or 0 for r in R], float)
    nr = sum(nreal.values())
    for name, q in (("v18", p18), ("v19", p)):
        o = {}
        for cut in (0.2, 0.5, 0.8):
            web = fake & np.isin(cat, list(WEB)) & (q >= cut)
            o[f"web_fakes_per_field@{cut}"] = round(float(area[web].sum() / max(nr, 1)), 3)
        o["web_fakes_per_field_nofilter"] = round(float(area[fake & np.isin(cat, list(WEB))].sum() / max(nr, 1)), 3)
        rc = (src == "real") & (y == 1)
        stars = np.array([r["star"] for r in R])
        for cut in (0.2, 0.5, 0.8):
            o[f"real_kept@{cut}"] = f"{int((q[rc] >= cut).sum())}/{int(rc.sum())}"
            ks = {s for s in np.unique(stars[rc]) if (q[rc & (stars == s)] >= cut).any()}
            o[f"real_stars_kept@{cut}"] = f"{len(ks)}/{len(np.unique(stars[rc]))}"
        for lab in ("steady", "catalogued_quiet"):
            m = np.array([r["label"] == lab for r in R]) & (src == "real")
            o[f"{lab}_flagged@0.5"] = f"{int((q[m] >= 0.5).sum())}/{int(m.sum())}"
        pl = src == "planted"
        o["planted_kept@0.5"] = round(float((q[pl] >= 0.5).mean()), 4) if pl.any() else None
        m = (src == "real") | fake
        try:
            o["auc_real_vs_rest"] = round(float(roc_auc_score(y[m], np.nan_to_num(q[m]))), 4)
        except ValueError:
            o["auc_real_vs_rest"] = None
        q1 = np.array([r["label"] == "catalogued_quiet" for r in R]); s1 = np.array([r["label"] == "steady" for r in R])
        if q1.sum() and s1.sum():
            yy = np.r_[np.ones(q1.sum()), np.zeros(s1.sum())]
            o["shortcut_quiet_vs_steady_auc"] = round(float(roc_auc_score(yy, np.nan_to_num(np.r_[q[q1], q[s1]]))), 3)
        out[name] = o
    return out


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--no-x", action="store_true"); ap.add_argument("--tag", default="v19")
    ap.add_argument("--save", action="store_true"); a = ap.parse_args()
    R, nreal = load()
    F = arr(R, "F"); X = arr(R, "X")
    Xall = F if a.no_x else np.column_stack([F, X])
    y = np.array([r["y"] for r in R]); g = np.array([r["group"] for r in R]); k = np.array([r["kind"] or "" for r in R])
    w = weights(R)
    print({s: int(sum(r["src"] == s for r in R)) for s in ("real", "fake", "planted")}, "groups", len(np.unique(g)),
          "positives real", int(sum(r["src"] == "real" and r["y"] == 1 for r in R)), flush=True)
    p = np.full(len(y), np.nan)
    for i, (tr, te) in enumerate(GroupKFold(6).split(Xall, y, g)):
        p[te] = fit_predict(Xall[tr], y[tr], w[tr], k[tr], g[tr], Xall[te], k[te])
        print("fold", i, "done", flush=True)
    res = report(R, nreal, p, a.tag)
    if not a.no_x:                                  # what the new features contribute (gain share, full-data expert)
        e = lgbm(0).fit(Xall, y, sample_weight=w)
        gain = e.booster_.feature_importance("gain"); names = [f"f{i}" for i in range(F.shape[1])] + X_NAMES
        order = np.argsort(-gain)[:15]
        res["top_gain"] = [(names[i], round(float(gain[i] / gain.sum()), 3)) for i in order]
        res["new_feature_gain_share"] = round(float(gain[F.shape[1]:].sum() / gain.sum()), 3)
    os.makedirs(os.path.join(HERE, "results"), exist_ok=True)
    json.dump(res, open(os.path.join(HERE, "results", f"{a.tag}.json"), "w"), indent=1)
    np.save(os.path.join(HERE, "results", f"{a.tag}_oof.npy"), p)
    print(json.dumps(res, indent=1))
    if a.save:
        save_bundle(Xall, y, w, k, g, R, a, F.shape[1], res)


def fit_full(X, y, w, k, g):
    """Final model on all rows: experts (judge inputs from inner-CV out-of-fold logits, as in fit_predict),
    then 5 judges.  Returns (experts {name: LGBM}, judges [LGBM])."""
    names = ["all", "move", "var"]
    mm = expert_masks(k)
    L = np.zeros((len(y), 3), np.float32); experts = {}
    for j, n in enumerate(names):
        m = mm[n] if (mm[n].sum() >= 50 and len(np.unique(y[mm[n]])) == 2) else mm["all"]
        oof = np.full(len(y), np.nan, np.float32)
        for a_, b_ in GroupKFold(3).split(X, y, g):
            fa = a_[m[a_]]
            if len(np.unique(y[fa])) < 2:
                continue
            oof[b_] = lgbm(11 + j).fit(X[fa], y[fa], sample_weight=w[fa]).predict_proba(X[b_])[:, 1]
        oof[np.isnan(oof)] = np.nanmean(oof)
        L[:, j] = logit(oof)
        experts[n] = lgbm(11 + j).fit(X[m], y[m], sample_weight=w[m])
    J = np.column_stack([L, X])
    judges = [lgbm(s, n=300, leaves=7).fit(J, y, sample_weight=w) for s in SEEDS]
    return experts, judges, J


def tree_arrays(model):
    """LightGBM -> the website's NumPy tree rows [feat, thr, dleft, miss, left, right, val, leaf] (v18 export)."""
    out = []
    for t in model.booster_.dump_model()["tree_info"]:
        rows = []

        def walk(nd):
            i = len(rows); rows.append(None)
            if "split_feature" not in nd:
                rows[i] = [0, 0.0, 0, 0, 0, 0, float(nd["leaf_value"]), 1]; return i
            if nd.get("decision_type", "<=") != "<=":
                raise ValueError("categorical split")
            l = walk(nd["left_child"]); r = walk(nd["right_child"])
            rows[i] = [int(nd["split_feature"]), float(nd["threshold"]), int(bool(nd.get("default_left", True))),
                       {"None": 0, "Zero": 1, "NaN": 2}[nd.get("missing_type", "None")], l, r, 0.0, 0]
            return i
        walk(t["tree_structure"]); out.append(np.array(rows, np.float64))
    return out


def save_bundle(X, y, w, k, g, R, a, n18, res):
    import joblib
    sys.path.insert(0, r"C:/Users/User/spherex-lens")
    from spherexlens.ml import imagefeat as SITE
    experts, judges, J = fit_full(X, y, w, k, g)
    order = ["all", "move", "var"]
    names = [f"v18_{i}" for i in range(n18)] + ([] if a.no_x else X_NAMES)
    v18b = joblib.load(r"C:/Users/User/spherex-lens/ml/models/real_bogus-rb-v18-2026.11.25.joblib")
    names[:n18] = list(v18b["feature_names"])                    # same 61 v18 input names
    version = f"rb-{a.tag}-2026.11.26"
    bundle = {"kind": "v19" if not a.no_x else "v18", "version": version, "feature_names": names,
              "expert_order": order, "experts": {e: tree_arrays(experts[e]) for e in order},
              "judges": [tree_arrays(j) for j in judges],
              "tiers": {"candidate": 0.5, "review": 0.2},
              "medians": np.nanmedian(J[np.array([r["src"] == "real" for r in R])], 0).tolist(),
              "note": "website-mode training: Track-4 labelled changes run through the website path (A4), "
                      "website-mode empty-sky fakes (C1), planted sources (A2); inputs v18's 61 + v19 features.",
              "cv": {kk: v for kk, v in res.items() if kk in ("v19",)}}
    # exactness: exported NumPy trees must reproduce LightGBM
    rng = np.random.default_rng(0); idx = rng.choice(len(X), min(400, len(X)), replace=False)
    Xs = X[idx]
    pe = {e: SITE.forest_proba(bundle["experts"][e], Xs) for e in order}
    Xj = np.column_stack([logit(pe[e])[:, None] for e in order] + [Xs]).astype(np.float32)
    p_np = np.mean([SITE.forest_proba(t, Xj) for t in bundle["judges"]], 0)
    Lg = np.column_stack([logit(experts[e].predict_proba(Xs)[:, 1]) for e in order])
    p_lgb = np.mean([j.predict_proba(np.column_stack([Lg, Xs]))[:, 1] for j in judges], 0)
    d = float(np.max(np.abs(p_np - p_lgb))); print("export parity max |diff|:", d); assert d < 1e-6
    out = os.path.join(HERE, "results", f"real_bogus-{version}.joblib")
    joblib.dump(bundle, out, compress=3)
    np.savez_compressed(os.path.join(HERE, "results", f"{a.tag}_parity.npz"), F=Xs, p=p_np)
    print("saved", out)


if __name__ == "__main__":
    main()
