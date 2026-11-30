"""Is the remaining web-vs-train difference just the website's top-10-by-S/N selection?
Re-run the adversarial test with training rows limited to the 10 highest-S/N rows per field and visit pair."""
import json, numpy as np, compare as C, glob, os
import lightgbm as lgb
from sklearn.model_selection import GroupKFold
from sklearn.metrics import roc_auc_score
fields = sorted(os.path.basename(f)[:-4] for f in glob.glob(os.path.join(C.HERE, "out", "*.npz")))
snr = C.NAMES.index("snr")
Fw, Ft, gw, gt = [], [], [], []
for f in fields:
    w = np.load(os.path.join(C.HERE, "out", f"{f}.npz"), allow_pickle=True); ok = np.isfinite(w["p"])
    t = C.train_rows(f)
    keep = []
    for pr in np.unique(t["pair"]):
        i = np.where(t["pair"] == pr)[0]; keep += list(i[np.argsort(-np.nan_to_num(t["F"][i, snr], nan=-1))[:10]])
    Fw.append(w["F"][ok]); gw += [f] * ok.sum(); Ft.append(t["F"][keep]); gt += [f] * len(keep)
Fw, Ft = np.vstack(Fw), np.vstack(Ft)
X = np.vstack([Fw, Ft]); y = np.r_[np.ones(len(Fw)), np.zeros(len(Ft))]; g = np.r_[gw, gt]
def adv(X):
    oof = np.zeros(len(y))
    for tr, te in GroupKFold(6).split(X, y, g):
        m = lgb.LGBMClassifier(n_estimators=300, num_leaves=15, learning_rate=0.05, verbose=-1, class_weight="balanced").fit(X[tr], y[tr])
        oof[te] = m.predict_proba(X[te])[:, 1]
    return round(float(roc_auc_score(y, oof)), 3)
res = {"top10_train_rows": int(len(Ft)), "adv_auc_top10": adv(X),
       "adv_auc_top10_without_snr": adv(np.delete(X, snr, axis=1)),
       "web_snr_median": float(np.nanmedian(Fw[:, snr])), "train_top10_snr_median": float(np.nanmedian(Ft[:, snr]))}
print(res); json.dump(res, open(os.path.join(C.HERE, "selcheck.json"), "w"), indent=1)
