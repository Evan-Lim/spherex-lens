"""
FINAL EXAM for the chosen recipe: LightGBM (tuned) + CNN, averaged.

Train on ALL 14 training fields (original + cross-provenance examples),
calibrate with isotonic regression on the balanced out-of-fold scores of the
same recipe, then score ONCE on the 4 locked fields (original + cross
examples), the real-sky objects and the unlabelled production detections.
Saves the trained models to ./final_model/.
"""
import json
import os
import time

import joblib
import numpy as np
import optuna
import torch
from sklearn.isotonic import IsotonicRegression

import common as C
import exp_cnn as NN
import exp_tabular as TAB
from exp_leak import load_cross, CROSS

OUT = os.path.join(C.HERE, "final_model")
os.makedirs(OUT, exist_ok=True)
SEEDS = 3


def main():
    t0 = time.time()
    d, x = C.load(), load_cross()
    A = {k: np.concatenate([d[k], x[k]]) for k in d}
    train_f, test_f = C.split_fields(A["field"])
    sky = np.isin(A["src"], [C.SRC["sky_mover"], C.SRC["sky_variable"]])
    tr = (A["y"] >= 0) & ~sky & np.isin(A["field"], train_f)
    te = (np.isin(A["field"], test_f) & (A["y"] >= 0)) | sky | (A["src"] == C.SRC["prod"])
    used = json.load(open(os.path.join(C.RES, "tab_features_used.json")))["used"]
    cols = [C.FEATURE_NAMES.index(n) for n in used]
    ytr = A["y"][tr].astype(int)

    # ---- LightGBM ----------------------------------------------------------
    res = json.load(open(os.path.join(C.RES, "tab_lgbm_tuned.json")))
    params = TAB.space("lgbm", optuna.trial.FixedTrial(res["params"]))
    pos_w = float((ytr == 0).sum() / max((ytr == 1).sum(), 1))
    gbm = TAB.make("lgbm", params, pos_w)
    gbm.fit(A["X"][tr][:, cols], ytr)
    p_gbm = gbm.predict_proba(A["X"][te][:, cols])[:, 1]
    joblib.dump({"model": gbm, "features": used}, os.path.join(OUT, "lgbm.joblib"))
    print(f"lgbm trained ({time.time() - t0:.0f}s)", flush=True)

    # ---- CNN (3 seeds) -------------------------------------------------------
    Ftr, Fte = NN.prep_features(A["X"][tr], A["X"][te])
    Str = A["stamps"][tr].astype(np.float32)
    Ste = A["stamps"][te].astype(np.float32)
    p_cnn = np.zeros(te.sum())
    for s in range(SEEDS):
        p, net = NN.fit_predict(Str, Ftr, ytr, Ste, Fte, False, C.SEED + 17 * s)
        p_cnn += p / SEEDS
        torch.save(net.state_dict(), os.path.join(OUT, f"cnn_seed{s}.pt"))
        print(f"cnn seed {s} trained ({time.time() - t0:.0f}s)", flush=True)

    # ---- calibration on the recipe's balanced OOF ----------------------------
    oy = np.load(os.path.join(C.HERE, "oof", "balanced_y.npy")).astype(int)
    op = (np.load(os.path.join(C.HERE, "oof", "balanced_lgbm.npy")) +
          np.load(os.path.join(C.HERE, "oof", "balanced_cnn.npy"))) / 2
    iso = IsotonicRegression(out_of_bounds="clip", y_min=0.0, y_max=1.0).fit(op, oy)
    joblib.dump(iso, os.path.join(OUT, "calibration_isotonic.joblib"))
    p = iso.predict((p_gbm + p_cnn) / 2)

    # ---- the exam ------------------------------------------------------------
    S = {k: v[te] for k, v in A.items()}
    locked = np.isin(S["field"], test_f) & (S["y"] >= 0) & \
        ~np.isin(S["src"], [C.SRC["sky_mover"], C.SRC["sky_variable"]])
    yl = S["y"][locked].astype(int)
    out = {"recipe": "lgbm+cnn (avg) + isotonic", "test_fields": test_f,
           "trained_on_fields": train_f, "n_train": int(tr.sum()),
           "locked": C.report(yl, p[locked], S["kind"][locked], S["src"][locked])}
    cr = {}
    for name, code in CROSS.items():
        m = locked & (S["src"] == code)
        if m.any():
            key = "false_positive_rate" if name == "fakemove_deep" else "recall"
            cr[name] = {"n": int(m.sum()), key: float((p[m] >= 0.5).mean())}
    out["locked_cross"] = cr
    by_field = {}
    for f in test_f:
        m = locked & (S["field"] == f)
        if m.any():
            yy, pp = S["y"][m].astype(int), p[m] >= 0.5
            by_field[f] = {"n": int(m.sum()), "n_real": int(yy.sum()),
                           "accuracy": float((pp == yy).mean()),
                           "false_positives": int((pp & (yy == 0)).sum()),
                           "missed_real": int((~pp & (yy == 1)).sum())}
    out["by_field"] = by_field
    skym = np.isin(S["src"], [C.SRC["sky_mover"], C.SRC["sky_variable"]])
    out["real_sky"] = {"n": int(skym.sum()), "scores": [round(float(v), 3) for v in p[skym]],
                       "recall_at_0.5": float((p[skym] >= 0.5).mean()) if skym.any() else None}
    prod = S["src"] == C.SRC["prod"]
    out["production_detections"] = {"n": int(prod.sum()),
                                    "share_scored_real": float((p[prod] >= 0.5).mean()),
                                    "by_kind": {C.KIND_NAME[k]: float((p[prod & (S["kind"] == k)] >= 0.5).mean())
                                                for k in (0, 1, 2) if (prod & (S["kind"] == k)).any()}}
    out["seconds"] = round(time.time() - t0)
    C.save("FINAL_EXAM", out)
    L = out["locked"]
    print("\n===== FINAL EXAM (4 locked fields, never seen) =====")
    print("fields:", test_f)
    o = L["overall"]
    print(f"overall  n={o['n']} real={o['n_real']}  accuracy={o['accuracy']:.4f} precision={o['precision']:.4f} "
          f"recall={o['recall']:.4f} PR-AUC={o['pr_auc']:.4f} ECE={o['ece']:.4f}")
    for k in ("dipole", "monopole", "monopole_negative"):
        b = L.get(k)
        if b:
            print(f"  {k:18s} n={b['n']:5d} real={b['n_real']:5d} accuracy={b['accuracy']:.4f} "
                  f"precision={b['precision']:.4f} recall={b['recall']:.4f} PR-AUC={b['pr_auc'] or 0:.4f}")
    print("fake movers called real: null-type", f"{L['fakemove_false_positive_rate']:.4f}",
          "| production-type", json.dumps(cr.get("fakemove_deep")))
    print("cross recall:", json.dumps({k: v for k, v in cr.items() if k != "fakemove_deep"}))
    print("by field:", json.dumps(by_field))
    print("real sky:", json.dumps(out["real_sky"]))
    print("production detections:", json.dumps(out["production_detections"]))


if __name__ == "__main__":
    main()
