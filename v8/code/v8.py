"""
Version 7: two-stage "simulation expert + real-sky judge", fully nested.

For each outer fold (held-out sky patches):
  stage 1  simulation expert: LightGBM on simulated rows of the TRAINING
           patches only.  Its opinion for the training rows comes from an
           INNER leave-patches-out loop (never from a model that saw that row).
  stage 2  real-sky judge: LightGBM on [logit(stage-1), physical residual
           clues, derived numbers, kind] using the training patches' REAL-SKY
           rows (weight wr) + simulated rows (weight ws).
  Held-out patches are scored by stage 1 (trained on all training patches)
  then stage 2.  Nothing from a held-out patch is used anywhere.

Targets: variables caught > 80 %, realistic asteroids caught > 80 %
(simulated: real-sky asteroids are ~absent), FA steady < 5 %, simulated
glitches < 5 %, ECE (real sky) < 10 %.
"""
import argparse
import json
import os
import time
import warnings

import lightgbm as lgb
import numpy as np
from sklearn.isotonic import IsotonicRegression
from sklearn.model_selection import GroupKFold

import common as C
import physics as PH
import v4
import v6

warnings.filterwarnings("ignore")
RS = os.path.join(C.HERE, "results", "v8")
os.makedirs(RS, exist_ok=True)
GLITCH = [1, 40, 41]        # production-like glitches: null_fld + realistic fake movers
GLITCH_ALL = [1, 3, 40, 41]


def logit(p):
    p = np.clip(p, 1e-5, 1 - 1e-5)
    return np.log(p / (1 - p))


def s1_model():
    return lgb.LGBMClassifier(verbose=-1, random_state=C.SEED, n_estimators=600, learning_rate=0.04,
                              num_leaves=31, min_child_samples=20, subsample=0.8, subsample_freq=1,
                              colsample_bytree=0.8, reg_lambda=1.0)


def s2_model(depth_leaves):
    return lgb.LGBMClassifier(verbose=-1, random_state=C.SEED, n_estimators=300, learning_rate=0.03,
                              num_leaves=depth_leaves, min_child_samples=10, subsample=0.8, subsample_freq=1,
                              colsample_bytree=0.8, reg_lambda=3.0)


def s2_inputs(A, p1, idx):
    phys = A["Xd"][idx][:, -len(PH.PHYS):]
    der = A["Xd"][idx][:, len(C.FEATURE_NAMES):len(C.FEATURE_NAMES) + len(v4.DERIVED)]
    base = A["Xd"][idx][:, [C.FEATURE_NAMES.index(n) for n in
                            ("snr", "fwhm_ratio", "psf_chi2", "bright_star_dist_arcsec", "bright_star_gmag",
                             "masked_frac", "kind_dipole", "kind_monopole", "kind_monopole_negative")]]
    return np.column_stack([logit(p1), phys, der, base]).astype(np.float32)


def run(A, wr, ws, leaves, k=6):
    y = A["y"].astype(int)
    R = A["is_real_sky"]
    S = ~R
    cols, _ = v6.cols_for(False)
    fields = np.array(sorted(set(A["field"])))
    p = np.zeros(len(y)); p1_all = np.zeros(len(y))
    for oi, (tri, tei) in enumerate(GroupKFold(k).split(fields, groups=fields)):
        trf, tef = fields[tri], fields[tei]
        tr = np.isin(A["field"], trf); te = np.isin(A["field"], tef)
        # stage-1 opinion on training rows: inner leave-patches-out
        p1_tr = np.zeros(len(y))
        for itr, ite in GroupKFold(5).split(trf, groups=trf):
            a = S & np.isin(A["field"], trf[itr])
            b = np.isin(A["field"], trf[ite])
            p1_tr[b] = s1_model().fit(A["Xd"][a][:, cols], y[a]).predict_proba(A["Xd"][b][:, cols])[:, 1]
        m1 = s1_model().fit(A["Xd"][S & tr][:, cols], y[S & tr])
        p1_te = m1.predict_proba(A["Xd"][te][:, cols])[:, 1]
        p1_all[te] = p1_te
        # stage 2 on training patches
        idx = np.where(tr)[0]
        w = np.where(R[idx], wr, ws)
        m2 = s2_model(leaves).fit(s2_inputs(A, p1_tr[idx], idx), y[idx], sample_weight=w)
        tidx = np.where(te)[0]
        p[tidx] = m2.predict_proba(s2_inputs(A, p1_te, tidx))[:, 1]
        print(f"  outer fold {oi + 1}/{k} done", flush=True)
    return p, p1_all


def evaluate(A, p, tag):
    y = A["y"].astype(int); R = A["is_real_sky"]; pr = p >= 0.5
    var = R & np.isin(A["src"], [21, 22, 23])
    out = {"tag": tag,
           "real_variables_caught": float(pr[var].mean()), "n_var": int(var.sum()),
           "gaia_var_caught": float(pr[R & (A["src"] == 21)].mean()),
           "vsx_caught": float(pr[R & (A["src"] == 22)].mean()),
           "real_sky_asteroids_caught": float(pr[R & (A["src"] == 20)].mean()) if (R & (A["src"] == 20)).any() else None,
           "n_real_sky_asteroids": int((R & (A["src"] == 20)).sum()),
           "realistic_asteroids_caught": float(pr[~R & (A["src"] == 30)].mean()),
           "fa_steady": float(pr[R & (y == 0)].mean()),
           "fa_glitch_production_like": float(pr[~R & np.isin(A["src"], GLITCH)].mean()),
           "fa_glitch_all": float(pr[~R & np.isin(A["src"], GLITCH_ALL)].mean()),
           "sim_real_caught": float(pr[~R & (y == 1)].mean()),
           "ece_real_sky": C.ece(y[R], p[R])}
    out["PASS"] = bool(out["real_variables_caught"] > .8 and out["gaia_var_caught"] > .8 and
                       out["vsx_caught"] > .8 and out["realistic_asteroids_caught"] > .8 and
                       out["fa_steady"] < .05 and out["fa_glitch_all"] < .05 and out["ece_real_sky"] < .10)
    return out


def show(r):
    print(f"[{r['tag']}] VARIABLES {r['real_variables_caught']:.3f} (gaia {r['gaia_var_caught']:.3f} vsx "
          f"{r['vsx_caught']:.3f}) | ASTEROIDS realistic {r['realistic_asteroids_caught']:.3f} | "
          f"FA steady {r['fa_steady']:.3f} | FA glitch {r['fa_glitch_all']:.3f} (prod-like "
          f"{r['fa_glitch_production_like']:.3f}) | ECE {r['ece_real_sky']:.3f} | PASS={r['PASS']}", flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--wr", type=float, default=30)
    ap.add_argument("--ws", type=float, default=1)
    ap.add_argument("--leaves", type=int, default=7)
    a = ap.parse_args()
    t0 = time.time()
    A = v6.load_all()
    tag = f"twostage_wr{a.wr:g}_ws{a.ws:g}_l{a.leaves}"
    p, p1 = run(A, a.wr, a.ws, a.leaves)
    np.save(os.path.join(RS, f"{tag}.npy"), p); np.save(os.path.join(RS, "stage1_oof.npy"), p1)
    r = evaluate(A, p, tag); r["seconds"] = round(time.time() - t0)
    r1 = evaluate(A, p1, "stage1 only (simulation expert)")
    json.dump({"two_stage": r, "stage1": r1}, open(os.path.join(RS, f"{tag}.json"), "w"), indent=1)
    show(r1); show(r)


if __name__ == "__main__":
    main()
