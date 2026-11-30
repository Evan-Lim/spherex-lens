"""
Smarter combiner for version 4: a small gradient-boosted "meta" model learns
WHEN to trust the tree model vs the image model, from their out-of-fold
scores plus the physical numbers (fractional change, brightness, kind).

Trained ONLY on the practice (OOF) predictions of the 14 training fields.
Evaluated with an inner GroupKFold, then applied to the locked fields.
Saves final_model_v4/meta.joblib.
"""
import json
import os

import joblib
import numpy as np
from sklearn.isotonic import IsotonicRegression
from sklearn.model_selection import GroupKFold

import common as C
import v3
import v4

OUT = os.path.join(C.HERE, "final_model_v4")


def logit(p):
    p = np.clip(p, 1e-5, 1 - 1e-5)
    return np.log(p / (1 - p))


def meta_X(p_g, p_c, stamps, kind):
    d = v4.derived(stamps)
    return np.column_stack([logit(p_g), logit(p_c), d[:, 2], np.abs(d[:, 2]), d[:, 3],
                            d[:, 4], d[:, 5], (kind == 0), (kind == 1), (kind == 2)]).astype(np.float32)


def meta_model():
    import lightgbm as lgb
    return lgb.LGBMClassifier(n_estimators=300, learning_rate=0.05, num_leaves=15,
                              min_child_samples=40, subsample=0.8, subsample_freq=1,
                              colsample_bytree=0.9, reg_lambda=1.0, verbose=-1,
                              random_state=C.SEED)


def main():
    A = [C.load(), v3.load_dir("data_cross"), v3.load_dir("data_star"), v3.load_dir("data_star2")]
    A = {k: np.concatenate([a[k] for a in A]) for k in A[0]}
    train_f, test_f = C.split_fields(A["field"])
    sky = np.isin(A["src"], [C.SRC["sky_mover"], C.SRC["sky_variable"]])
    tr = (A["y"] >= 0) & ~sky & np.isin(A["field"], train_f)
    T = {k: v[tr] for k, v in A.items()}
    o = np.load(os.path.join(C.HERE, "oof", "v4_oof.npz"))
    assert np.array_equal(o["y"], T["y"].astype(int)), "OOF rows do not line up"
    y = T["y"].astype(int)
    Z = meta_X(o["lgbm"], o["cnn"], T["stamps"], T["kind"])
    p = np.zeros(len(y))
    for a, b in GroupKFold(5).split(Z, y, T["field"]):
        p[b] = meta_model().fit(Z[a], y[a]).predict_proba(Z[b])[:, 1]
    r = C.report(y, p, T["kind"], T["src"])
    r["by_source"] = v4.per_source(T["y"], p, T["src"])
    print("META OOF", C.short(r))
    print("   stars:", json.dumps({k: v for k, v in r["by_source"].items() if k.startswith("star")}))
    meta = meta_model().fit(Z, y)
    iso = IsotonicRegression(out_of_bounds="clip", y_min=0.0, y_max=1.0).fit(p, y)
    joblib.dump({"meta": meta, "iso": iso}, os.path.join(OUT, "meta.joblib"))
    C.save("v4_meta_oof", r)


if __name__ == "__main__":
    main()
