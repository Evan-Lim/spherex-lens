"""
Version 9: two simulation experts (trees on numbers + CNN on pictures) and a
real-sky judge, fully nested leave-patches-out.

Stage-1 opinions for the TRAINING rows of each outer fold come from an inner
leave-patches-out loop; held-out patches never enter any stage.  The expensive
part (stage-1 opinions) is computed once and cached to ./results/v9/stage1.npz;
stage 2 can then be re-fitted quickly for different weightings:

  python v9.py stage1                 # ~45-60 min (GPU)
  python v9.py stage2 --wr 300 --wg 5 --wo 0.1
"""
import argparse
import json
import os
import time
import warnings

import lightgbm as lgb
import numpy as np
from sklearn.model_selection import GroupKFold

import common as C
import exp_cnn as NN
import physics as PH
import v4
import v6
import v8

warnings.filterwarnings("ignore")
RS = os.path.join(C.HERE, "results", "v9")
os.makedirs(RS, exist_ok=True)
K_OUT, K_IN = 6, 3
GLITCH = [1, 3, 40, 41]


def cnn_fit_predict(A, tr_mask, te_idx):
    y = A["y"].astype(int)
    idx = np.where(tr_mask)[0]
    Ftr, Fte = NN.prep_features(A["Xd"][idx], A["Xd"][te_idx])
    p, _ = NN.fit_predict(A["stamps"][idx].astype(np.float32), Ftr, y[idx],
                          A["stamps"][te_idx].astype(np.float32), Fte, False, C.SEED)
    return p


def stage1():
    t0 = time.time()
    A = v6.load_all()
    y = A["y"].astype(int); S = ~A["is_real_sky"]
    cols, _ = v6.cols_for(False)
    fields = np.array(sorted(set(A["field"])))
    outer = list(GroupKFold(K_OUT).split(fields, groups=fields))
    # p_in[f][row] : opinion for training rows of outer fold f (inner OOF);  p_out[row]: held-out opinion
    p_in_g = np.zeros((K_OUT, len(y))); p_in_c = np.zeros((K_OUT, len(y)))
    p_out_g = np.zeros(len(y)); p_out_c = np.zeros(len(y))
    for oi, (tri, tei) in enumerate(outer):
        trf, tef = fields[tri], fields[tei]
        te = np.where(np.isin(A["field"], tef))[0]
        for itr, ite in GroupKFold(K_IN).split(trf, groups=trf):
            a = S & np.isin(A["field"], trf[itr]); b = np.where(np.isin(A["field"], trf[ite]))[0]
            p_in_g[oi, b] = v8.s1_model().fit(A["Xd"][a][:, cols], y[a]).predict_proba(A["Xd"][b][:, cols])[:, 1]
            p_in_c[oi, b] = cnn_fit_predict(A, a, b)
            print(f"  outer {oi + 1} inner fold done ({time.time() - t0:.0f}s)", flush=True)
        a = S & np.isin(A["field"], trf)
        p_out_g[te] = v8.s1_model().fit(A["Xd"][a][:, cols], y[a]).predict_proba(A["Xd"][te][:, cols])[:, 1]
        p_out_c[te] = cnn_fit_predict(A, a, te)
        print(f"outer fold {oi + 1}/{K_OUT} done ({time.time() - t0:.0f}s)", flush=True)
    np.savez(os.path.join(RS, "stage1.npz"), p_in_g=p_in_g, p_in_c=p_in_c, p_out_g=p_out_g,
             p_out_c=p_out_c, outer_test=np.array([np.isin(A["field"], fields[tei]) for _, tei in outer]))
    for name, p in (("stage1 trees", p_out_g), ("stage1 CNN", p_out_c), ("stage1 avg", (p_out_g + p_out_c) / 2)):
        v8.show(v8.evaluate(A, p, name))


def s2_inputs(A, pg, pc, idx):
    base = v8.s2_inputs(A, pg[idx], idx)            # logit(trees) + physics + derived + base
    return np.column_stack([base, v8.logit(pc[idx]), v8.logit(pc[idx]) - v8.logit(pg[idx])])


def stage2(wr, wg, wo, leaves, save=True):
    A = v6.load_all()
    y = A["y"].astype(int); R = A["is_real_sky"]
    z = np.load(os.path.join(RS, "stage1.npz"))
    p = np.zeros(len(y))
    for oi in range(K_OUT):
        te = z["outer_test"][oi]; tr = ~te
        idx = np.where(tr)[0]; tidx = np.where(te)[0]
        w = np.where(R[idx], wr, np.where(np.isin(A["src"][idx], GLITCH), wg, wo))
        m = v8.s2_model(leaves).fit(s2_inputs(A, z["p_in_g"][oi], z["p_in_c"][oi], idx), y[idx], sample_weight=w)
        p[tidx] = m.predict_proba(s2_inputs(A, z["p_out_g"], z["p_out_c"], tidx))[:, 1]
    tag = f"v9_wr{wr:g}_wg{wg:g}_wo{wo:g}_l{leaves}"
    r = v8.evaluate(A, p, tag)
    if save:
        np.save(os.path.join(RS, f"{tag}.npy"), p)
        json.dump(r, open(os.path.join(RS, f"{tag}.json"), "w"), indent=1)
    v8.show(r)
    return r, p


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("mode")
    ap.add_argument("--wr", type=float, default=300)
    ap.add_argument("--wg", type=float, default=5)
    ap.add_argument("--wo", type=float, default=0.1)
    ap.add_argument("--leaves", type=int, default=7)
    a = ap.parse_args()
    if a.mode == "stage1":
        stage1()
    else:
        stage2(a.wr, a.wg, a.wo, a.leaves)


if __name__ == "__main__":
    main()
