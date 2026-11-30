"""Website-pipeline test, step 2 (run with the spherex-ml venv).

Same sky, two pipelines:
  web   = webtest/out/<field>.npz  (app.get_dashboard on the freshly re-ingested data_cache)
  train = track4/realexam8/<field>.npz  (the research pipeline the v18 model was trained/tested on)
Both scored with the SAME served bundle (ml/models/real_bogus-rb-v18-2026.11.25.joblib).
Reports: per-field counts, adversarial AUC web-vs-train, biggest feature shifts, score agreement on
position-matched detections, and the few labelled stars in these fields.
"""
import glob, json, os, sys
import numpy as np
import joblib
import lightgbm as lgb
from sklearn.model_selection import GroupKFold
from sklearn.metrics import roc_auc_score

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, r"C:/Users/User/spherex-ml/v17")
sys.path.insert(0, r"C:/Users/User/spherex-lens")
import v17a                                   # noqa: E402  (training feature construction)
from spherexlens.ml import v18 as V          # noqa: E402  (served predict)

B = joblib.load(r"C:/Users/User/spherex-lens/ml/models/real_bogus-rb-v18-2026.11.25.joblib")
NAMES = list(B["feature_names"])
MATCH_ARCSEC = 6.0


def train_rows(field):
    z = np.load(os.path.join(r"C:/Users/User/spherex-ml/v18/track4/realexam8", f"{field}.npz"), allow_pickle=True)
    A = {k: z[k] for k in ("X", "stamps", "CF", "COL")}
    A = v17a.add_stamp_feats(A)
    F, names = v17a.block(A)
    assert names == NAMES, "training block columns differ from served feature names"
    return dict(F=F, ra=z["ra"].astype(float), dec=z["dec"].astype(float), label4=z["label4"].astype(str),
                pair=z["pair"].astype(str), detector=z["detector"].astype(str))


def sep(ra1, dec1, ra2, dec2):
    c = np.cos(np.radians(dec1))
    return np.hypot((ra1 - ra2) * c, dec1 - dec2) * 3600


def main():
    fields = sorted(os.path.basename(f)[:-4] for f in glob.glob(os.path.join(HERE, "out", "*.npz")))
    rows, Fw, Ft, gw, gt = [], [], [], [], []
    matched = []          # (field, p_web, p_train_median, label)
    lab_rows = []
    for f in fields:
        w = np.load(os.path.join(HERE, "out", f"{f}.npz"), allow_pickle=True)
        t = train_rows(f)
        pt, _ = V.predict(B, t["F"])
        pw = w["p"]
        ok = np.isfinite(pw)
        Fw.append(w["F"][ok]); gw += [f] * ok.sum()
        Ft.append(t["F"]); gt += [f] * len(t["F"])
        n_m = 0
        for i in np.where(ok)[0]:
            s = sep(w["ra"][i], w["dec"][i], t["ra"], t["dec"])
            j = np.where(s < MATCH_ARCSEC)[0]
            if len(j):
                n_m += 1
                lab = [l for l in t["label4"][j] if l != "none"]
                matched.append((f, float(pw[i]), float(np.nanmedian(pt[j])), lab[0] if lab else "none",
                                float(s[j].min())))
        for l in ("changed_real", "steady", "catalogued_quiet"):
            for j in np.where(t["label4"] == l)[0]:
                s = sep(t["ra"][j], t["dec"][j], w["ra"], w["dec"]) if len(w["ra"]) else np.array([])
                k = np.where(s < MATCH_ARCSEC)[0]
                lab_rows.append((f, l, float(pt[j]), bool(len(k)), float(pw[k].max()) if len(k) else np.nan))
        rows.append(dict(field=f, web_dets=int(len(pw)), web_scored=int(ok.sum()),
                         web_cand=int((w["tier"] == "candidate").sum()), web_review=int((w["tier"] == "review").sum()),
                         train_rows=int(len(t["F"])), train_cand=int((pt >= 0.5).sum()),
                         matched=n_m, order=list(w["order"])))
    Fw, Ft = np.vstack(Fw), np.vstack(Ft)
    gw, gt = np.array(gw), np.array(gt)

    # adversarial validation: can a model tell website rows from training rows? (grouped by field)
    X = np.vstack([Fw, Ft]); y = np.r_[np.ones(len(Fw)), np.zeros(len(Ft))]; g = np.r_[gw, gt]
    oof = np.zeros(len(y)); imp = np.zeros(X.shape[1])
    for tr, te in GroupKFold(6).split(X, y, g):
        m = lgb.LGBMClassifier(n_estimators=300, num_leaves=15, learning_rate=0.05, verbose=-1,
                               class_weight="balanced").fit(X[tr], y[tr])
        oof[te] = m.predict_proba(X[te])[:, 1]; imp += m.booster_.feature_importance("gain")
    auc = roc_auc_score(y, oof)
    top = np.argsort(-imp)[:10]
    shifts = []
    for k in top:
        a, b = Fw[:, k], Ft[:, k]
        shifts.append(dict(feature=NAMES[k], gain_share=round(float(imp[k] / imp.sum()), 3),
                           web_median=float(np.nanmedian(a)) if np.isfinite(a).any() else None,
                           train_median=float(np.nanmedian(b)) if np.isfinite(b).any() else None,
                           web_missing=round(float(np.mean(~np.isfinite(a))), 3),
                           train_missing=round(float(np.mean(~np.isfinite(b))), 3)))
    # per-feature-only AUC (drop each top feature and re-test is expensive; report single-feature AUCs)
    single = {}
    for k in top:
        v = np.nan_to_num(X[:, k], nan=-9e9)
        a_ = roc_auc_score(y, v); single[NAMES[k]] = round(float(max(a_, 1 - a_)), 3)

    M = np.array([(m[1], m[2]) for m in matched]) if matched else np.zeros((0, 2))
    agree = None
    if len(M):
        cw, ct = M[:, 0] >= 0.5, M[:, 1] >= 0.5
        agree = dict(n=int(len(M)), both_low=int((~cw & ~ct).sum()), both_cand=int((cw & ct).sum()),
                     web_only_cand=int((cw & ~ct).sum()), train_only_cand=int((~cw & ct).sum()),
                     spearman=float(np.corrcoef(np.argsort(np.argsort(M[:, 0])), np.argsort(np.argsort(M[:, 1])))[0, 1]),
                     median_abs_diff=float(np.median(np.abs(M[:, 0] - M[:, 1]))))
    res = dict(fields=rows, adversarial_auc=round(float(auc), 3), top_shifts=shifts, single_feature_auc=single,
               agreement=agree, matched=matched, labelled=lab_rows,
               totals=dict(web_scored=int(len(Fw)), train_rows=int(len(Ft)),
                           web_cand=int(sum(r["web_cand"] for r in rows)),
                           web_review=int(sum(r["web_review"] for r in rows))))
    json.dump(res, open(os.path.join(HERE, "webtest_results.json"), "w"), indent=1, default=str)
    print(json.dumps({k: v for k, v in res.items() if k not in ("matched", "labelled")}, indent=1, default=str))
    print("labelled:", *lab_rows, sep="\n  ")


if __name__ == "__main__":
    main()
