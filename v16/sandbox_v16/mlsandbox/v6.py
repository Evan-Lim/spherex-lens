"""
Version 5: train on simulations + REAL-SKY labels, judged leave-patches-out.

Every real-sky question is scored by a model that never saw its sky patch
(GroupKFold over patches: train on the other patches' simulated AND real
examples, predict the held-out patches).  Targets (user, 2026-11-15):
  real caught > 80 %, each source (asteroid / gaia_var / vsx) > 80 %,
  false alarms on steady stars < 5 %, simulated glitches < 5 %, ECE < 10 %.

  python v5.py lgbm  [--w 20] [--nofrac]
  python v5.py cnn   [--w 20]
"""
import argparse
import glob
import json
import os
import time
import warnings

import numpy as np
from sklearn.model_selection import GroupKFold

import common as C
import v3
import v4
import physics as PH

warnings.filterwarnings("ignore")
RS = os.path.join(C.HERE, "results", "v6")
os.makedirs(RS, exist_ok=True)
REAL_SRC = {20: "asteroid", 21: "gaia_var", 22: "vsx", 23: "neowise_var", 24: "gaia_pm"}
GLITCH_SRC = {1: "null_fld", 2: "fakemove", 3: "null_band", 9: "fakemove_deep"}
FEATS = list(C.FEATURE_NAMES) + list(v4.DERIVED) + list(PH.PHYS)


def load_all():
    syn = [C.load(), v3.load_dir("data_cross"), v3.load_dir("data_star"),
           v3.load_dir("data_star2"), v3.load_dir("data_ast")]
    if os.environ.get("REALISTIC_FAKEMOVE", "1") == "1":
        syn.append(v3.load_dir("data_fm2"))
    S = {k: np.concatenate([a[k] for a in syn]) for k in syn[0]}
    if os.environ.get("REALISTIC_FAKEMOVE", "1") == "1":
        # drop the unrealistic 0.15-1.0 px fake movers (src 2, 9)
        keep0 = ~np.isin(S["src"], [2, 9])
        S = {k: v[keep0] for k, v in S.items()}
    sky = np.isin(S["src"], [C.SRC["sky_mover"], C.SRC["sky_variable"]])
    keep = (S["y"] >= 0) & ~sky
    S = {k: v[keep] for k, v in S.items()}
    R = v3.load_dir(os.environ.get("REAL_DIR", "realexam3"))
    keep = R["y"] >= 0
    R = {k: v[keep] for k, v in R.items()}
    S["is_real_sky"] = np.zeros(len(S["y"]), bool)
    R["is_real_sky"] = np.ones(len(R["y"]), bool)
    A = {k: np.concatenate([S[k], R[k]]) for k in S}
    A["Xd"] = np.concatenate([A["X"], v4.derived(A["stamps"]), PH.physics(A["stamps"])], 1).astype(np.float32)
    return A


def cols_for(nofrac):
    used = json.load(open(os.path.join(C.RES, "tab_features_used.json")))["used"] + list(v4.DERIVED) + list(PH.PHYS)
    if nofrac:
        used = [u for u in used if u not in ("frac_change", "frac_change_b")]
    return [FEATS.index(u) for u in used], used


def evaluate(A, p, tag):
    y = A["y"].astype(int)
    R = A["is_real_sky"]
    out = {"tag": tag}
    pr = p >= 0.5
    real = R & (y == 1)
    out["real_caught"] = float(pr[real].mean())
    for code, name in REAL_SRC.items():
        m = R & (A["src"] == code)
        if m.any():
            out[f"caught_{name}"] = float(pr[m].mean()); out[f"n_{name}"] = int(m.sum())
    steady = R & (y == 0)
    out["false_alarm_steady"] = float(pr[steady].mean())
    g = ~R & np.isin(A["src"], list(GLITCH_SRC))
    out["false_alarm_sim_glitch"] = float(pr[g].mean())
    out["ece_real_sky"] = C.ece(y[R], p[R])
    out["ece_all"] = C.ece(y, p)
    out["sim_real_caught"] = float(pr[~R & (y == 1)].mean())
    ok = (out["real_caught"] > .8 and out["false_alarm_steady"] < .05 and
          all(out.get(f"caught_{s}", 1) > .8 for s in ("asteroid", "gaia_var", "vsx")) and
          out["false_alarm_sim_glitch"] < .05 and out["ece_real_sky"] < .10)
    out["PASS"] = bool(ok)
    return out


def show(r):
    s = (f"[{r['tag']}] real {r['real_caught']:.3f} | ast {r.get('caught_asteroid', 0):.3f} "
         f"gaia {r.get('caught_gaia_var', 0):.3f} vsx {r.get('caught_vsx', 0):.3f} | "
         f"FA steady {r['false_alarm_steady']:.3f} | FA glitch {r['false_alarm_sim_glitch']:.3f} | "
         f"ECE {r['ece_real_sky']:.3f} | sim-real {r['sim_real_caught']:.3f} | PASS={r['PASS']}")
    print(s, flush=True)


def folds(A, k=6):
    return list(GroupKFold(k).split(A["y"], A["y"], A["field"]))


def run_lgbm(A, w, nofrac, params=None, ws=1.0):
    import lightgbm as lgb
    cols, _ = cols_for(nofrac)
    p = np.zeros(len(A["y"]))
    y = A["y"].astype(int)
    wt = np.where(A["is_real_sky"], w, ws)
    params = params or dict(n_estimators=700, learning_rate=0.03, num_leaves=31, min_child_samples=20,
                            subsample=0.8, subsample_freq=1, colsample_bytree=0.8, reg_lambda=1.0)
    for tr, te in folds(A):
        m = lgb.LGBMClassifier(verbose=-1, random_state=C.SEED, **params)
        m.fit(A["Xd"][tr][:, cols], y[tr], sample_weight=wt[tr])
        p[te] = m.predict_proba(A["Xd"][te][:, cols])[:, 1]
    return p


def run_cnn(A, w, use_feat=False):
    import exp_cnn as NN
    y = A["y"].astype(int)
    p = np.zeros(len(y))
    for tr, te in folds(A):
        # oversample real-sky rows w times (the CNN loss has no sample weights)
        rr = tr[A["is_real_sky"][tr]]
        idx = np.concatenate([tr] + [rr] * int(max(w - 1, 0)))
        Ftr, Fte = NN.prep_features(A["Xd"][idx], A["Xd"][te])
        p[te], _ = NN.fit_predict(A["stamps"][idx].astype(np.float32), Ftr, y[idx],
                                  A["stamps"][te].astype(np.float32), Fte, use_feat, C.SEED)
    return p


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("model")
    ap.add_argument("--w", type=float, default=20)
    ap.add_argument("--nofrac", action="store_true")
    ap.add_argument("--ws", type=float, default=1.0)
    ap.add_argument("--tag", default="")
    a = ap.parse_args()
    t0 = time.time()
    A = load_all()
    print(f"rows {len(A['y'])}: simulated {int((~A['is_real_sky']).sum())}, real-sky "
          f"{int(A['is_real_sky'].sum())} ({int((A['is_real_sky'] & (A['y'] == 1)).sum())} real), "
          f"patches {len(set(A['field']))}", flush=True)
    tag = a.tag or f"{a.model}_w{a.w:g}_ws{a.ws:g}{'_nofrac' if a.nofrac else ''}"
    if a.model == "lgbm":
        p = run_lgbm(A, a.w, a.nofrac, ws=a.ws)
    else:
        p = run_cnn(A, a.w, a.model == "hybrid")
    np.save(os.path.join(RS, f"{tag}.npy"), p)
    r = evaluate(A, p, tag)
    r["seconds"] = round(time.time() - t0)
    json.dump(r, open(os.path.join(RS, f"{tag}.json"), "w"), indent=1)
    show(r)


if __name__ == "__main__":
    main()
