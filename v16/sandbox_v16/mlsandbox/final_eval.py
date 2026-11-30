"""
The final exam: train the chosen recipe on ALL 14 training fields, calibrate
on its out-of-fold scores, then score ONCE on the 4 locked test fields, the
real-sky objects, and the unlabelled production detections.

  python final_eval.py <recipe>      e.g.  lgbm  |  hybrid  |  lgbm+hybrid

Every component is refit here from scratch; the OOF files are used only for
the isotonic calibration (no test-field data is seen before scoring).
"""
import json
import os
import sys

import numpy as np
from sklearn.isotonic import IsotonicRegression

import common as C
import exp_cnn as NN
import exp_tabular as TAB

OOF = os.path.join(C.HERE, "oof")


def tab_component(family, d, tr_mask, te_mask):
    res = json.load(open(os.path.join(C.RES, f"tab_{family}_tuned.json")))
    import optuna
    params = TAB.space(family, optuna.trial.FixedTrial(res["params"]))
    y = d["y"][tr_mask].astype(int)
    pos_w = float((y == 0).sum() / max((y == 1).sum(), 1))
    used = json.load(open(os.path.join(C.RES, "tab_features_used.json")))["used"]
    cols = [C.FEATURE_NAMES.index(n) for n in used]
    m = TAB.make(family, params, pos_w)
    m.fit(d["X"][tr_mask][:, cols], y)
    return (m.predict_proba(d["X"][te_mask][:, cols])[:, 1],
            np.load(os.path.join(OOF, f"tab_{family}_tuned.npy")))


def nn_component(mode, d, tr_mask, te_mask, seeds=3):
    Ftr, Fte = NN.prep_features(d["X"][tr_mask], d["X"][te_mask])
    S_tr = d["stamps"][tr_mask].astype(np.float32)
    S_te = d["stamps"][te_mask].astype(np.float32)
    y = d["y"][tr_mask].astype(int)
    acc = np.zeros(te_mask.sum())
    for s in range(seeds):
        p, _ = NN.fit_predict(S_tr, Ftr, y, S_te, Fte, mode == "hybrid", C.SEED + 17 * s)
        acc += p
    oof_name = f"nn_{mode}"
    for cand in (f"nn_{mode}_s3", f"nn_{mode}"):
        if os.path.exists(os.path.join(OOF, cand + ".npy")):
            oof_name = cand
            break
    return acc / seeds, np.load(os.path.join(OOF, oof_name + ".npy"))


def main():
    recipe = sys.argv[1]
    d = C.load(include_band_null=os.environ.get("BAND_NULL", "1") == "1")
    train_f, test_f = C.split_fields(d["field"])
    lab = C.trainable(d)
    tr = lab & np.isin(d["field"], train_f)
    te_all = np.isin(d["field"], test_f) | np.isin(d["src"], [C.SRC["sky_mover"], C.SRC["sky_variable"]]) \
        | (d["src"] == C.SRC["prod"])
    parts_te, parts_oof = [], []
    for comp in recipe.split("+"):
        if comp in ("cnn", "hybrid"):
            p, o = nn_component(comp, d, tr, te_all)
        else:
            p, o = tab_component(comp, d, tr, te_all)
        parts_te.append(p); parts_oof.append(o)
    p_te = np.mean(parts_te, 0)
    p_oof = np.mean(parts_oof, 0)
    y_oof = np.load(os.path.join(OOF, "y.npy"))
    iso = IsotonicRegression(out_of_bounds="clip", y_min=0.0, y_max=1.0).fit(p_oof, y_oof)
    p_cal = iso.predict(p_te)

    sub = {k: v[te_all] for k, v in d.items()}
    locked = np.isin(sub["field"], test_f) & (sub["y"] >= 0) & \
        ~np.isin(sub["src"], [C.SRC["sky_mover"], C.SRC["sky_variable"]])
    out = {"recipe": recipe, "test_fields": test_f}
    for tag, p in (("raw", p_te), ("calibrated", p_cal)):
        out[tag] = C.report(sub["y"][locked].astype(int), p[locked], sub["kind"][locked], sub["src"][locked])
    sky = np.isin(sub["src"], [C.SRC["sky_mover"], C.SRC["sky_variable"]])
    out["real_sky"] = {"n": int(sky.sum()), "recall_at_0.5": float((p_cal[sky] >= 0.5).mean()) if sky.any() else None,
                       "scores": [round(float(v), 3) for v in p_cal[sky]]}
    prod = sub["src"] == C.SRC["prod"]
    out["production_detections"] = {"n": int(prod.sum()),
                                     "share_scored_real": float((p_cal[prod] >= 0.5).mean()) if prod.any() else None}
    C.save(f"final_{recipe.replace('+', '_')}", out)
    np.save(os.path.join(OOF, f"final_{recipe.replace('+', '_')}_test.npy"), p_cal)
    print(json.dumps({k: out[k] for k in ("recipe", "test_fields", "real_sky", "production_detections")}, indent=1))
    print("LOCKED TEST (calibrated):", C.short(out["calibrated"]))
    for k in ("dipole", "monopole", "monopole_negative"):
        b = out["calibrated"].get(k) or {}
        print(f"  {k:18s} n={b.get('n')} real={b.get('n_real')} precision={b.get('precision', 0):.3f} "
              f"recall={b.get('recall', 0):.3f} PR-AUC={b.get('pr_auc') or 0:.3f} accuracy={b.get('accuracy', 0):.3f}")


if __name__ == "__main__":
    main()
