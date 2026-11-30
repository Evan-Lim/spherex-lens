"""v19 training (25 Nov 2026) - the parts of the v19 plan that the available data supports.

Business problem 2 ("never seen live data") -> TIME SPLIT: every v19 number is measured on data from a
LATER period than the training data.
  variable / co-add head : train real rows from DR1-only visit pairs; test rows from pairs that involve QR3
  asteroid head (research): train fields from the earlier 60% of the period; test the later 40%
Plan items done here: M1 thresholds chosen on training-period scores only; M2 review tier by purity;
M3 per-detector asteroid thresholds; M4 shortcut checks; M5 simplified variable model vs the v18 recipe.
Not possible yet (no data): Zooniverse labels, MPChecker, Gaia DR4, rows from the website's re-ingested pipeline.
  python train_v19.py var | ast"""
import glob, json, os, sys, time
import numpy as np, joblib, lightgbm as lgb
from sklearn.model_selection import GroupKFold
from sklearn.metrics import roc_auc_score

sys.path.insert(0, r"C:/Users/User/spherex-ml/v17"); sys.path.insert(0, r"C:/Users/User/spherex-ml/v18")
import v17a as V

OUT = os.path.dirname(os.path.abspath(__file__)); os.makedirs(os.path.join(OUT, "results"), exist_ok=True)
T4 = r"C:/Users/User/spherex-ml/v18/track4/realexam8"
WR = 3000.0


def jdump(o, name):
    json.dump(o, open(os.path.join(OUT, "results", name), "w"), indent=1, default=float)


def shortcut_checks(lab4, gmag, p):
    """M4: quiet-variable vs steady AUC (want ~0.5) and changed-vs-not AUC inside brightness bins."""
    out = {}
    q = np.isin(lab4, ["steady", "catalogued_quiet"])
    if q.sum() > 10 and len(set(lab4[q])) == 2:
        out["quiet_vs_steady_auc"] = round(roc_auc_score((lab4[q] == "catalogued_quiet").astype(int), p[q]), 3)
    bins = {}
    for lo, hi in [(0, 14), (14, 15.5), (15.5, 17), (17, 25)]:
        b = (gmag >= lo) & (gmag < hi); pos = b & (lab4 == "changed_real"); neg = b & q
        if pos.sum() >= 3 and neg.sum() >= 3:
            bins[f"G{lo}-{hi}"] = {"auc": round(roc_auc_score(np.r_[np.ones(pos.sum()), np.zeros(neg.sum())], np.r_[p[pos], p[neg]]), 3),
                                   "n_pos": int(pos.sum()), "n_neg": int(neg.sum())}
        else:
            bins[f"G{lo}-{hi}"] = {"n_pos": int(pos.sum()), "n_neg": int(neg.sum()), "auc": None}
    out["auc_by_brightness"] = bins
    return out


# ------------------------------------------------------------------ variable / co-add head
def run_var():
    t0 = time.time()
    a = type("a", (), {"real_dir": T4, "quiet_neg": True, "star_weight": True})()
    Ss = [V.load_dir(d) for d in V.SYN]; Sd = {k: np.concatenate([q[k] for q in Ss]) for k in Ss[0]}
    keep = (Sd["y"] >= 0) & ~np.isin(Sd["src"], [2, 9, 4, 5]); Sd = {k: v[keep] for k, v in Sd.items()}
    R = V.load_real(a)
    extra = {k: [] for k in ("coll_B", "label4", "fc_B", "sig_B", "gmag", "star_uid")}
    for p in sorted(glob.glob(os.path.join(T4, "*.npz"))):
        z = np.load(p, allow_pickle=True)
        if len(z["y"]) == 0: continue
        for k in extra: extra[k].append(z[k])
    extra = {k: np.concatenate(v) for k, v in extra.items()}
    lab = R["y"] >= 0
    R = {k: v[lab] for k, v in R.items()}; extra = {k: v[lab] for k, v in extra.items()}
    A = {k: np.concatenate([Sd[k], R[k]]) for k in Sd}
    nS = len(Sd["y"]); S = np.zeros(len(A["y"]), bool); S[:nS] = True; RR = ~S
    A = V.add_stamp_feats(A); F, names = V.block(A); y = A["y"].astype(int); field = A["field"]
    coll = np.r_[np.array([""] * nS), extra["coll_B"].astype(str)]
    train_real = RR & (coll == "dr1"); test_real = RR & np.isin(coll, ["dr1,qr3", "qr3"])
    soft = V.soft_real(A, RR)
    print(f"var: sims {S.sum()} | real train (DR1 pairs) {train_real.sum()} ({int(y[train_real].sum())} changed) | "
          f"real test (QR3 pairs) {test_real.sum()} ({int(y[test_real].sum())} changed)", flush=True)
    EX = ["all", "move", "var"]
    # experts on simulations only; honest opinions for sim rows via inner GroupKFold by field
    sim_fields = np.unique(field[S])
    p_in = {e: np.zeros(len(y)) for e in EX}; experts = {}
    for e in EX:
        m_e = V.expert_mask(e, A, S)
        for tr, te in GroupKFold(3).split(sim_fields, groups=sim_fields):
            trm = m_e & np.isin(field, sim_fields[tr]); tem = S & np.isin(field, sim_fields[te])
            p_in[e][tem] = V.lgbm().fit(F[trm], y[trm]).predict_proba(F[tem])[:, 1]
        experts[e] = V.lgbm().fit(F[m_e], y[m_e])
        p_in[e][RR] = experts[e].predict_proba(F[RR])[:, 1]          # real rows never seen by experts
    def judge_fit(rows, seeds=(1, 2, 3, 4, 5)):
        w = np.where(RR[rows], WR * soft[rows], np.where(np.isin(A["src"][rows], V.GLITCH), 2.0, 1.0))
        Xj = V.s2_inputs(F, names, p_in, rows)
        return [V.judge(s).fit(Xj, y[rows], sample_weight=w) for s in seeds]
    def judge_pred(models, rows):
        Xj = V.s2_inputs(F, names, p_in, rows); return np.mean([m.predict_proba(Xj)[:, 1] for m in models], 0)
    def simple_fit(rows):
        w = np.where(RR[rows], WR * soft[rows], 1.0)
        return lgb.LGBMClassifier(verbose=-1, random_state=1, n_estimators=600, learning_rate=0.03, num_leaves=15,
                                  min_child_samples=20, subsample=0.8, subsample_freq=1, colsample_bytree=0.8,
                                  reg_lambda=3.0, n_jobs=8).fit(F[rows], y[rows], sample_weight=w)
    # training-period out-of-fold scores (for M1 thresholds) by patch
    tr_idx = np.where(S | train_real)[0]; tr_real_idx = np.where(train_real)[0]
    pf = np.unique(field[train_real])
    oof = {"v18_recipe": np.full(len(y), np.nan), "v19_simple": np.full(len(y), np.nan)}
    for tr, te in GroupKFold(5).split(pf, groups=pf):
        rows = np.where(S | (train_real & np.isin(field, pf[tr])))[0]; tst = np.where(train_real & np.isin(field, pf[te]))[0]
        oof["v18_recipe"][tst] = judge_pred(judge_fit(rows, seeds=(1, 2, 3)), tst)
        oof["v19_simple"][tst] = simple_fit(rows).predict_proba(F[tst])[:, 1]
    final = {"v18_recipe": judge_fit(tr_idx), "v19_simple": simple_fit(tr_idx)}
    te_idx = np.where(test_real)[0]
    score = {"v18_recipe": judge_pred(final["v18_recipe"], te_idx), "v19_simple": final["v19_simple"].predict_proba(F[te_idx])[:, 1]}
    yt = y[te_idx]
    l4 = extra["label4"][np.isin(extra["coll_B"].astype(str), ["dr1,qr3", "qr3"])]
    gm = extra["gmag"][np.isin(extra["coll_B"].astype(str), ["dr1,qr3", "qr3"])].astype(float)
    su = extra["star_uid"][np.isin(extra["coll_B"].astype(str), ["dr1,qr3", "qr3"])].astype(str)
    fcB = extra["fc_B"][np.isin(extra["coll_B"].astype(str), ["dr1,qr3", "qr3"])]; sgB = extra["sig_B"][np.isin(extra["coll_B"].astype(str), ["dr1,qr3", "qr3"])]
    meas = (np.abs(np.nan_to_num(fcB)) >= 0.07) & (np.nan_to_num(sgB) >= 2)
    st_tr = train_real & (y == 0)
    res = {"split": "train: real rows from DR1-only visit pairs (+ all simulations); test: rows from pairs involving QR3",
           "n_train_real": int(train_real.sum()), "n_test": int(len(te_idx)), "n_test_changed": int(yt.sum()),
           "n_test_stars_changed": int(len(set(su[yt == 1])))}
    for name, p in score.items():
        o = oof[name]; ok = np.isfinite(o)
        thr_c = float(np.quantile(o[ok & (y == 0)], 0.98)) if (ok & (y == 0)).sum() else 0.5      # M1: 2% steady FA, train period
        thr_r = float(np.quantile(o[ok & (y == 0)], 0.95)) if (ok & (y == 0)).sum() else 0.2      # review: 5%
        r = {"auc": round(roc_auc_score(yt, p), 4), "thresholds_from_training_period": {"candidate": round(thr_c, 4), "review": round(thr_r, 4)}}
        for tag, thr in (("at_0.5", 0.5), ("at_train_candidate", thr_c)):
            h = p >= thr
            r[tag] = {"caught": [int(h[yt == 1].sum()), int((yt == 1).sum())], "false_alarms": [int(h[yt == 0].sum()), int((yt == 0).sum())],
                      "caught_wilson": V.wilson(int(h[yt == 1].sum()), int((yt == 1).sum())),
                      "stars_caught": [len(set(su[(yt == 1) & h])), len(set(su[yt == 1]))]}
            hm = h | meas
            r[tag]["ml_or_measurement"] = {"caught": [int(hm[yt == 1].sum()), int((yt == 1).sum())], "false_alarms": [int(hm[yt == 0].sum()), int((yt == 0).sum())],
                                           "stars_caught": [len(set(su[(yt == 1) & hm])), len(set(su[yt == 1]))]}
        rv = (p >= thr_r) & (p < thr_c); r["review_band"] = {"n": int(rv.sum()), "real_share": round(float(yt[rv].mean()), 3) if rv.any() else None}
        r["shortcut_checks"] = shortcut_checks(l4, gm, p)
        r["ece"] = round(V.ece(yt, p), 4)
        res[name] = r
        print(name, json.dumps({k: r[k] for k in ("auc", "at_0.5", "review_band")}), flush=True)
    res["measurement_only"] = {"caught": [int(meas[yt == 1].sum()), int((yt == 1).sum())], "false_alarms": [int(meas[yt == 0].sum()), int((yt == 0).sum())]}
    jdump(res, "v19_var_timesplit.json")
    joblib.dump({"experts": experts, "v18_recipe_judges": final["v18_recipe"], "v19_simple": final["v19_simple"], "feature_names": names},
                os.path.join(OUT, "results", "v19_var_timesplit_models.joblib"), compress=3)
    print(f"var done in {time.time() - t0:.0f}s", flush=True)


# ------------------------------------------------------------------ asteroid head (single-exposure research head)
def run_ast():
    import ast_head as AH
    t0 = time.time()
    R = AH.load("astexam8"); f2g = dict(zip(R["field"], R["grp"])); Sm = AH.load("sim8_single", sim=True, f2g=f2g)
    ep = {}
    for p in sorted(glob.glob(os.path.join(AH.T5, "astexam8", "*.npz"))):
        z = np.load(p, allow_pickle=True)
        if len(z["y"]): ep[os.path.basename(p)[:-4]] = float(max(z["epoch_mjd"]))
    t = np.array([ep[f] for f in R["field"]]); cut = float(np.quantile(np.unique(t), 0.6))
    early = t < cut; late = ~early
    src = R["src"]; y = np.where(src == 20, 1, 0)
    hi = (src == 50) & (np.isin(R["gtype"], list(AH.HI_TYPES)) | (np.char.find(R["grule"].astype(str), "b") >= 0))
    lab = (src == 20) | (src == 26) | hi; unl = (src == 25) | ((src == 50) & ~hi)
    _, _, F2, names = AH.features(dict(R)); _, _, S2, _ = AH.features(dict(Sm))
    det = R["det"]; fld = R["field"]
    print(f"ast: cut MJD {cut:.1f} | early fields {len(set(fld[early]))} (ast {(early & (src == 20)).sum()}) | "
          f"late fields {len(set(fld[late]))} (ast {(late & (src == 20)).sum()})", flush=True)
    def fit(rows):
        Xtr = np.vstack([F2[rows], S2]); ytr = np.r_[y[rows], Sm["y"].astype(int)]
        w = np.r_[np.where(unl[rows], 0.3, 1.0), np.full(len(S2), 0.5)]; pos = ytr == 1; w[pos] *= (~pos).sum() / pos.sum() * 0.5
        return AH.model().fit(Xtr, ytr, sample_weight=w)
    trainable = (lab | unl)
    # training-period OOF by sky group, for thresholds (M1/M2/M3)
    g = R["grp"]; ge = np.unique(g[early]); o = np.full(len(y), np.nan)
    for tr, te in GroupKFold(5).split(ge, groups=ge):
        rows = np.where(trainable & early & np.isin(g, ge[tr]))[0]; tst = np.where(early & np.isin(g, ge[te]))[0]
        o[tst] = fit(rows).predict_proba(F2[tst])[:, 1]
    m = fit(np.where(trainable & early)[0]); p = m.predict_proba(F2)[:, 1]
    nf_e = len(set(fld[early])); nf_l = len(set(fld[late]))
    def thr_budget(scores, mask, nfields, budget):
        s = np.sort(scores[mask])[::-1]; k = int(round(budget * nfields)); return float(s[min(k, len(s) - 1)])
    res = {"split": f"time: train fields with epoch < MJD {cut:.1f}, test later fields", "n_fields_train": nf_e, "n_fields_test": nf_l,
           "auc_test_ast_vs_steady_glitch": round(roc_auc_score(y[late & lab], p[late & lab]), 4)}
    # global threshold (as v18) vs per-detector thresholds (M3), both set on training-period OOF
    thr_g = thr_budget(o, early & unl & np.isfinite(o), nf_e, 0.25)
    thr_d = {}
    for d in range(1, 7):
        md = early & unl & np.isfinite(o) & (det == d); nfd = len(set(fld[early & (det == d)]))
        thr_d[d] = thr_budget(o, md, nfd, 0.25) if md.sum() else thr_g
    for tag, hit in (("global_threshold", p >= thr_g), ("per_detector_thresholds", np.array([p[i] >= thr_d[det[i]] for i in range(len(p))]))):
        a = late & (src == 20)
        r = {"asteroids_caught": [int(hit[a].sum()), int(a.sum())], "caught_wilson": V.wilson(int(hit[a].sum()), int(a.sum())),
             "unexplained_per_field": round(float(hit[late & unl].sum()) / nf_l, 3),
             "asteroid_share_of_flags": round(float(hit[a].sum()) / max(1, int(hit[late & (unl | hi | (src == 26) | (src == 20))].sum())), 3),
             "hi_glitch_passed": [int(hit[late & hi].sum()), int((late & hi).sum())],
             "steady_flagged": [int(hit[late & (src == 26)].sum()), int((late & (src == 26)).sum())],
             "per_detector": {f"D{d}": {"caught": [int(hit[a & (det == d)].sum()), int((a & (det == d)).sum())],
                                         "unexplained_per_field": round(float(hit[late & unl & (det == d)].sum()) / max(1, len(set(fld[late & (det == d)]))), 3)}
                              for d in range(1, 7)}}
        res[tag] = r
        print(tag, json.dumps({k: r[k] for k in ("asteroids_caught", "unexplained_per_field", "asteroid_share_of_flags", "hi_glitch_passed")}), flush=True)
    res["thresholds"] = {"global": round(thr_g, 4), "per_detector": {f"D{d}": round(v, 4) for d, v in thr_d.items()}}
    # M2: review tier by purity -- lowest floor (on training-period OOF) where the band below public keeps >= 10% asteroids
    floor = None
    for f in np.quantile(o[early & np.isfinite(o)], np.linspace(0.5, 0.995, 60)):
        band = early & np.isfinite(o) & (o >= f) & (o < thr_g)
        if band.sum() >= 20 and (src[band] == 20).mean() >= 0.10:
            floor = float(f); break
    rb = late & (p >= floor) & (p < thr_g) if floor is not None else np.zeros(len(p), bool)
    res["review_tier_by_purity"] = {"floor_from_training_period": None if floor is None else round(floor, 4),
                                    "test_band_size_per_field": round(float(rb.sum()) / nf_l, 3),
                                    "test_band_asteroid_share": round(float((src[rb] == 20).mean()), 3) if rb.any() else None,
                                    "note": "None = no band below the public threshold reaches 10% asteroids: no review tier for asteroids"}
    print("review tier:", json.dumps(res["review_tier_by_purity"]), flush=True)
    jdump(res, "v19_ast_timesplit.json")
    joblib.dump({"model": m, "feature_names": names, "thresholds": res["thresholds"], "review_floor": floor},
                os.path.join(OUT, "results", "v19_ast_timesplit_model.joblib"), compress=3)
    print(f"ast done in {time.time() - t0:.0f}s", flush=True)


if __name__ == "__main__":
    {"var": run_var, "ast": run_ast}[sys.argv[1]]()
