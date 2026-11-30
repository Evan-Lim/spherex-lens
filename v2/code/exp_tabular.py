"""
Approach A: gradient-boosted trees on the 22 production features.

For each model family: Optuna search on grouped (by field) CV of the 14
training fields, then out-of-fold (OOF) predictions with the best params.
Also: the shortcut check (shape-only model) and the old production recipe.
Writes results/tab_*.json and oof/tab_*.npy.
"""
import os
import sys
import time
import warnings

import numpy as np
import optuna
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import average_precision_score
from sklearn.model_selection import GroupKFold

import common as C

warnings.filterwarnings("ignore")
optuna.logging.set_verbosity(optuna.logging.WARNING)
OOF = os.path.join(C.HERE, "oof")
os.makedirs(OOF, exist_ok=True)
N_TRIALS = int(os.environ.get("TRIALS", "40"))


def make(family, params, pos_w):
    if family == "hgb":
        return HistGradientBoostingClassifier(random_state=C.SEED, **params)
    if family == "lgbm":
        import lightgbm as lgb
        return lgb.LGBMClassifier(random_state=C.SEED, verbose=-1, scale_pos_weight=pos_w, **params)
    if family == "xgb":
        import xgboost as xgb
        return xgb.XGBClassifier(random_state=C.SEED, tree_method="hist", device="cuda",
                                 eval_metric="aucpr", scale_pos_weight=pos_w, **params)
    if family == "cat":
        from catboost import CatBoostClassifier
        return CatBoostClassifier(random_seed=C.SEED, verbose=0, task_type="GPU",
                                  scale_pos_weight=pos_w, **params)
    raise ValueError(family)


def space(family, t):
    if family == "hgb":
        return dict(learning_rate=t.suggest_float("lr", 0.02, 0.3, log=True),
                    max_leaf_nodes=t.suggest_int("leaves", 8, 128, log=True),
                    min_samples_leaf=t.suggest_int("msl", 5, 200, log=True),
                    l2_regularization=t.suggest_float("l2", 1e-4, 10, log=True),
                    max_iter=t.suggest_int("iters", 100, 800))
    if family == "lgbm":
        return dict(learning_rate=t.suggest_float("lr", 0.01, 0.3, log=True),
                    num_leaves=t.suggest_int("leaves", 8, 256, log=True),
                    min_child_samples=t.suggest_int("mcs", 5, 200, log=True),
                    subsample=t.suggest_float("sub", 0.5, 1.0), subsample_freq=1,
                    colsample_bytree=t.suggest_float("col", 0.4, 1.0),
                    reg_lambda=t.suggest_float("l2", 1e-4, 10, log=True),
                    n_estimators=t.suggest_int("n", 100, 1200))
    if family == "xgb":
        return dict(learning_rate=t.suggest_float("lr", 0.01, 0.3, log=True),
                    max_depth=t.suggest_int("depth", 3, 10),
                    min_child_weight=t.suggest_float("mcw", 0.5, 20, log=True),
                    subsample=t.suggest_float("sub", 0.5, 1.0),
                    colsample_bytree=t.suggest_float("col", 0.4, 1.0),
                    reg_lambda=t.suggest_float("l2", 1e-3, 10, log=True),
                    n_estimators=t.suggest_int("n", 100, 1200))
    if family == "cat":
        return dict(learning_rate=t.suggest_float("lr", 0.02, 0.3, log=True),
                    depth=t.suggest_int("depth", 4, 9),
                    l2_leaf_reg=t.suggest_float("l2", 1, 20, log=True),
                    iterations=t.suggest_int("n", 200, 1500))


def oof_predict(family, params, X, y, g, folds):
    p = np.zeros(len(y))
    pos_w = float((y == 0).sum() / max((y == 1).sum(), 1))
    for tr, te in folds:
        m = make(family, params, pos_w)
        m.fit(X[tr], y[tr])
        p[te] = m.predict_proba(X[te])[:, 1]
    return p


def main():
    d = C.load(include_band_null=os.environ.get("BAND_NULL", "1") == "1")
    train_f, test_f = C.split_fields(d["field"])
    m = C.trainable(d) & np.isin(d["field"], train_f)
    X, y, g = d["X"][m], d["y"][m].astype(int), d["field"][m]
    kind, src = d["kind"][m], d["src"][m]
    # drop features that carry no information in this data (all missing or
    # constant: asteroid match, spectral indices, n_pairs_seen in the eval)
    keep = [j for j in range(X.shape[1])
            if len(np.unique(X[np.isfinite(X[:, j]), j])) >= 2]
    global USED
    USED = [C.FEATURE_NAMES[j] for j in keep]
    print("features used:", USED, flush=True)
    C.save("tab_features_used", {"used": USED})
    X = X[:, keep]
    folds = list(GroupKFold(n_splits=5).split(X, y, g))
    print(f"train rows {len(y)} (real {y.sum()}), fields {len(set(g))}; test fields {test_f}", flush=True)
    np.save(os.path.join(OOF, "y.npy"), y); np.save(os.path.join(OOF, "kind.npy"), kind)
    np.save(os.path.join(OOF, "src.npy"), src); np.save(os.path.join(OOF, "field.npy"), g)

    # shortcut check: shape only
    sc = [USED.index(n) for n in ("kind_dipole", "kind_monopole", "kind_monopole_negative")]
    p_sc = oof_predict("hgb", {}, X[:, sc], y, g, folds)
    r = C.report(y, p_sc, kind, src); C.save("tab_shortcut_shape_only", r)
    print("SHORTCUT shape-only    ", C.short(r), flush=True)

    # old production recipe (defaults)
    p0 = oof_predict("hgb", {}, X, y, g, folds)
    r = C.report(y, p0, kind, src); C.save("tab_hgb_default", r)
    np.save(os.path.join(OOF, "tab_hgb_default.npy"), p0)
    print("hgb default (current)  ", C.short(r), flush=True)

    for family in (os.environ.get("FAMILIES", "lgbm,xgb,cat,hgb")).split(","):
        t0 = time.time()

        def objective(t):
            params = space(family, t)
            p = oof_predict(family, params, X, y, g, folds[:3])
            idx = np.concatenate([te for _, te in folds[:3]])
            # optimise the WORST kind's PR-AUC: no kind may be sacrificed
            scores = []
            for k in (0, 1, 2):
                mk = kind[idx] == k
                if mk.sum() and len(np.unique(y[idx][mk])) == 2:
                    scores.append(average_precision_score(y[idx][mk], p[idx][mk]))
            return min(scores) if scores else 0.0

        study = optuna.create_study(direction="maximize",
                                    sampler=optuna.samplers.TPESampler(seed=C.SEED))
        study.optimize(objective, n_trials=N_TRIALS)
        best = space(family, optuna.trial.FixedTrial(study.best_params))
        p = oof_predict(family, best, X, y, g, folds)
        r = C.report(y, p, kind, src)
        r["params"] = study.best_params; r["search_min_kind_prauc"] = study.best_value
        C.save(f"tab_{family}_tuned", r)
        np.save(os.path.join(OOF, f"tab_{family}_tuned.npy"), p)
        print(f"{family:6s} tuned ({time.time()-t0:.0f}s) ", C.short(r), flush=True)


if __name__ == "__main__":
    main()
