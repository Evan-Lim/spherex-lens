"""
Version 3: original + cross-provenance + star-anchored examples.

1. Out-of-fold (GroupKFold by field, 14 training fields) for LightGBM and CNN,
   reported overall, per kind, per source (star examples separately).
2. Final: train lgbm + cnn(3 seeds) on all 14 fields, isotonic-calibrate on
   the OOF average, then ONE pass over the 4 locked fields + the REAL EXAM
   (real-sky variables detected by the pipeline) + production detections.
"""
import glob
import json
import os
import time
import warnings

import joblib
import numpy as np
import optuna
import torch
from sklearn.isotonic import IsotonicRegression
from sklearn.model_selection import GroupKFold

import common as C
import exp_cnn as NN
import exp_tabular as TAB

warnings.filterwarnings("ignore")
EXTRA = {"inj_null": 8, "fakemove_deep": 9, "inj_band": 10,
         "star_var": 11, "star_move": 12, "star_var_n": 13,
         "star_var2": 14, "star_move2": 15, "star_var2_n": 16}
DERIVED = ("flux_a", "flux_b", "frac_change", "frac_change_b", "log_flux_a", "log_flux_b", "d_centre")


def derived(stamps):
    """Physical numbers an astronomer checks first, measured from the stamps
    (layer = asinh(value / 3 sigma)): brightness in each epoch inside the
    central 5x5 px, and the FRACTIONAL change.  Residuals around bright stars
    are a few %; real variables are often tens of %."""
    v = 3.0 * np.sinh(stamps.astype(np.float32))
    c = slice(8, 13)
    fa = v[:, 0, c, c].sum((1, 2)); fb = v[:, 1, c, c].sum((1, 2))
    d = v[:, 2, c, c].sum((1, 2))
    return np.column_stack([fa, fb, (fb - fa) / np.maximum(np.abs(fa), 1.0),
                            (fb - fa) / np.maximum(np.abs(fb), 1.0),
                            np.log10(1 + np.abs(fa)), np.log10(1 + np.abs(fb)), d]).astype(np.float32)
OUT = os.path.join(C.HERE, "final_model_v4")
os.makedirs(OUT, exist_ok=True)


def load_dir(name):
    parts = []
    for p in sorted(glob.glob(os.path.join(C.HERE, name, "*.npz"))):
        d = np.load(p)
        n = len(d["y"])
        parts.append(dict(X=d["X"], stamps=d["stamps"], y=d["y"], kind=d["kind"], src=d["src"],
                          snr=d["inj_snr"], extra=d["extra"],
                          field=np.array([os.path.basename(p)[:-4]] * n)))
    return {k: np.concatenate([q[k] for q in parts]) for k in parts[0]}


def per_source(y, p, src):
    out = {}
    for name, code in list(C.SRC.items()) + list(EXTRA.items()):
        m = (src == code) & (y >= 0)
        if m.any():
            lab = int(np.round(y[m].mean()))
            out[name] = {"n": int(m.sum()), ("recall" if lab == 1 else "false_positive_rate"):
                         float((p[m] >= 0.5).mean())}
    return out


def lgbm_fit(Xtr, ytr, cols):
    res = json.load(open(os.path.join(C.RES, "tab_lgbm_tuned.json")))
    params = TAB.space("lgbm", optuna.trial.FixedTrial(res["params"]))
    pos_w = float((ytr == 0).sum() / max((ytr == 1).sum(), 1))
    m = TAB.make("lgbm", params, pos_w)
    m.fit(Xtr[:, cols], ytr)
    return m


def main():
    t0 = time.time()
    A = [C.load(), load_dir("data_cross"), load_dir("data_star"), load_dir("data_star2")]
    A = {k: np.concatenate([a[k] for a in A]) for k in A[0]}
    A["src"] = A["src"].copy()
    n_old = sum(len(a) for a in [])  # noqa
    A["X"] = np.concatenate([A["X"], derived(A["stamps"])], 1)
    train_f, test_f = C.split_fields(A["field"])
    used = json.load(open(os.path.join(C.RES, "tab_features_used.json")))["used"]
    names = list(C.FEATURE_NAMES) + list(DERIVED)
    used = used + list(DERIVED)
    cols = [names.index(n) for n in used]
    sky = np.isin(A["src"], [C.SRC["sky_mover"], C.SRC["sky_variable"]])
    lab = (A["y"] >= 0) & ~sky
    tr_all = lab & np.isin(A["field"], train_f)
    T = {k: v[tr_all] for k, v in A.items()}
    y = T["y"].astype(int)
    print(f"train rows {len(y)} (real {y.sum()}); star rows "
          f"{int(np.isin(T['src'], [11, 12, 13]).sum())}", flush=True)

    # ---- 1. out-of-fold ------------------------------------------------------
    fields = np.array(sorted(set(T["field"])))
    oof = {"lgbm": np.zeros(len(y)), "cnn": np.zeros(len(y)), "hybrid": np.zeros(len(y))}
    for tri, tei in GroupKFold(5).split(fields, groups=fields):
        a = np.isin(T["field"], fields[tri]); b = np.isin(T["field"], fields[tei])
        oof["lgbm"][b] = lgbm_fit(T["X"][a], y[a], cols).predict_proba(T["X"][b][:, cols])[:, 1]
        Ftr, Fte = NN.prep_features(T["X"][a], T["X"][b])
        oof["cnn"][b], _ = NN.fit_predict(T["stamps"][a].astype(np.float32), Ftr, y[a],
                                          T["stamps"][b].astype(np.float32), Fte, False, C.SEED)
        oof["hybrid"][b], _ = NN.fit_predict(T["stamps"][a].astype(np.float32), Ftr, y[a],
                                             T["stamps"][b].astype(np.float32), Fte, True, C.SEED)
        print(f"  fold done ({time.time() - t0:.0f}s)", flush=True)
    res = {}
    for name, p in list(oof.items()) + [("lgbm+cnn", (oof["lgbm"] + oof["cnn"]) / 2),
                                         ("lgbm+hybrid", (oof["lgbm"] + oof["hybrid"]) / 2),
                                         ("all3", (oof["lgbm"] + oof["cnn"] + oof["hybrid"]) / 3)]:
        r = C.report(y, p, T["kind"], T["src"])
        r["by_source"] = per_source(T["y"], p, T["src"])
        res[name] = r
        print(f"OOF {name:9s} {C.short(r)}", flush=True)
        print(f"    star recall: " + json.dumps({k: v for k, v in r['by_source'].items()
                                                if k.startswith('star')}), flush=True)
    C.save("v4_oof", res)
    np.savez(os.path.join(C.HERE, "oof", "v4_oof.npz"), y=y, kind=T["kind"], src=T["src"],
             field=T["field"], **oof)

    # ---- 2. final model + exams ---------------------------------------------
    gbm = lgbm_fit(T["X"], y, cols)
    te = (np.isin(A["field"], test_f) & lab) | sky | (A["src"] == C.SRC["prod"])
    S = {k: v[te] for k, v in A.items()}
    p_g = gbm.predict_proba(S["X"][:, cols])[:, 1]
    Ftr, Fte = NN.prep_features(T["X"], S["X"])
    p_c = np.zeros(te.sum())
    for s in range(3):
        p, net = NN.fit_predict(T["stamps"].astype(np.float32), Ftr, y,
                                S["stamps"].astype(np.float32), Fte, False, C.SEED + 17 * s)
        p_c += p / 3
        torch.save(net.state_dict(), os.path.join(OUT, f"cnn_seed{s}.pt"))
    joblib.dump({"model": gbm, "features": used}, os.path.join(OUT, "lgbm.joblib"))
    iso = IsotonicRegression(out_of_bounds="clip", y_min=0.0, y_max=1.0).fit(
        (oof["lgbm"] + oof["cnn"]) / 2, y)
    joblib.dump(iso, os.path.join(OUT, "calibration_isotonic.joblib"))
    p = iso.predict((p_g + p_c) / 2)
    locked = np.isin(S["field"], test_f) & (S["y"] >= 0) & \
        ~np.isin(S["src"], [C.SRC["sky_mover"], C.SRC["sky_variable"]])
    out = {"test_fields": test_f,
           "locked": C.report(S["y"][locked].astype(int), p[locked], S["kind"][locked], S["src"][locked]),
           "locked_by_source": per_source(S["y"][locked], p[locked], S["src"][locked])}
    skym = np.isin(S["src"], [C.SRC["sky_mover"], C.SRC["sky_variable"]])
    out["REAL_EXAM"] = {"n": int(skym.sum()), "scores": [round(float(v), 3) for v in p[skym]],
                        "lgbm_raw": [round(float(v), 3) for v in p_g[skym]],
                        "cnn_raw": [round(float(v), 3) for v in p_c[skym]],
                        "passed": int((p[skym] >= 0.5).sum())}
    prod = S["src"] == C.SRC["prod"]
    out["production_detections"] = {"n": int(prod.sum()), "share_scored_real": float((p[prod] >= 0.5).mean()),
                                    "score_quartiles": [round(float(q), 3) for q in np.percentile(p[prod], [25, 50, 75])]}
    C.save("v4_FINAL", out)
    o = out["locked"]["overall"]
    print("\n===== V4 FINAL (locked fields) =====")
    print(f"accuracy={o['accuracy']:.4f} precision={o['precision']:.4f} recall={o['recall']:.4f} PR-AUC={o['pr_auc']:.4f}")
    for k in ("dipole", "monopole", "monopole_negative"):
        b = out["locked"].get(k)
        if b:
            print(f"  {k:18s} n={b['n']} accuracy={b['accuracy']:.4f} precision={b['precision']:.4f} recall={b['recall']:.4f}")
    print("locked by source:", json.dumps(out["locked_by_source"]))
    print("REAL EXAM:", json.dumps(out["REAL_EXAM"]))
    print("production:", json.dumps(out["production_detections"]))
    print(f"total {time.time() - t0:.0f}s")


if __name__ == "__main__":
    main()
