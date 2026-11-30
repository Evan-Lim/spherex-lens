"""
Leak test + balanced retraining.

Phase 1 (leak test): train on the ORIGINAL training examples only, predict the
cross-provenance examples of the held-out fold's fields:
    inj_null / inj_band   real sources in "null-type" image pairs
    fakemove_deep         bogus dipoles in the production deep pair
An honest model keeps recall high and false positives low on these.

Phase 2 (balanced): train on original + cross examples, OOF over all of them.

  python exp_leak.py lgbm|cnn|hybrid
"""
import glob
import json
import os
import sys
import time
import warnings

import numpy as np
from sklearn.model_selection import GroupKFold

import common as C
import exp_cnn as NN
import exp_tabular as TAB

warnings.filterwarnings("ignore")
CROSS = {"inj_null": 8, "fakemove_deep": 9, "inj_band": 10}


def load_cross():
    parts = []
    for p in sorted(glob.glob(os.path.join(C.HERE, "data_cross", "*.npz"))):
        d = np.load(p)
        n = len(d["y"])
        parts.append(dict(X=d["X"], stamps=d["stamps"], y=d["y"], kind=d["kind"], src=d["src"],
                          snr=d["inj_snr"], extra=d["extra"],
                          field=np.array([os.path.basename(p)[:-4]] * n)))
    return {k: np.concatenate([q[k] for q in parts]) for k in parts[0]}


def model_fit_predict(name, Xtr, Str, ytr, Xte, Ste, cols):
    if name in ("cnn", "hybrid"):
        Ftr, Fte = NN.prep_features(Xtr, Xte)
        p, _ = NN.fit_predict(Str, Ftr, ytr, Ste, Fte, name == "hybrid", C.SEED)
        return p
    res = json.load(open(os.path.join(C.RES, f"tab_{name}_tuned.json")))
    import optuna
    params = TAB.space(name, optuna.trial.FixedTrial(res["params"]))
    pos_w = float((ytr == 0).sum() / max((ytr == 1).sum(), 1))
    m = TAB.make(name, params, pos_w)
    m.fit(Xtr[:, cols], ytr)
    return m.predict_proba(Xte[:, cols])[:, 1]


def cross_report(y, p, src):
    out = {}
    for k, v in CROSS.items():
        m = src == v
        if m.any():
            if k == "fakemove_deep":
                out[k] = {"n": int(m.sum()), "false_positive_rate": float((p[m] >= 0.5).mean())}
            else:
                out[k] = {"n": int(m.sum()), "recall": float((p[m] >= 0.5).mean())}
    return out


def main():
    name = sys.argv[1]
    d = C.load()
    x = load_cross()
    train_f, test_f = C.split_fields(d["field"])
    used = json.load(open(os.path.join(C.RES, "tab_features_used.json")))["used"]
    cols = [C.FEATURE_NAMES.index(n) for n in used]
    mo = C.trainable(d) & np.isin(d["field"], train_f)
    mx = np.isin(x["field"], train_f)
    O = {k: v[mo] for k, v in d.items()}
    X = {k: v[mx] for k, v in x.items()}
    fields = np.array(sorted(set(O["field"])))
    gkf = list(GroupKFold(5).split(fields, groups=fields))
    t0 = time.time()

    # ---- phase 1: leak test --------------------------------------------------
    p_leak = np.zeros(len(X["y"]))
    for tr_i, te_i in gkf:
        trf, tef = fields[tr_i], fields[te_i]
        a = np.isin(O["field"], trf)
        b = np.isin(X["field"], tef)
        p_leak[b] = model_fit_predict(name, O["X"][a], O["stamps"][a].astype(np.float32),
                                      O["y"][a].astype(int), X["X"][b],
                                      X["stamps"][b].astype(np.float32), cols)
    leak = cross_report(X["y"], p_leak, X["src"])
    print(f"[{name}] LEAK TEST (trained on original only) {json.dumps(leak)} ({time.time()-t0:.0f}s)", flush=True)

    # ---- phase 2: balanced training ----------------------------------------
    A = {k: np.concatenate([O[k], X[k]]) for k in O}
    p_bal = np.zeros(len(A["y"]))
    for tr_i, te_i in gkf:
        trf, tef = fields[tr_i], fields[te_i]
        a = np.isin(A["field"], trf)
        b = np.isin(A["field"], tef)
        p_bal[b] = model_fit_predict(name, A["X"][a], A["stamps"][a].astype(np.float32),
                                     A["y"][a].astype(int), A["X"][b],
                                     A["stamps"][b].astype(np.float32), cols)
    r = C.report(A["y"].astype(int), p_bal, A["kind"], A["src"])
    r["cross"] = cross_report(A["y"], p_bal, A["src"])
    r["leak_test"] = leak
    C.save(f"balanced_{name}", r)
    np.save(os.path.join(C.HERE, "oof", f"balanced_{name}.npy"), p_bal)
    if name == "lgbm":
        for k in ("y", "kind", "src", "field"):
            np.save(os.path.join(C.HERE, "oof", f"balanced_{k}.npy"), A[k])
    print(f"[{name}] BALANCED OOF {C.short(r)}", flush=True)
    print(f"[{name}] BALANCED cross {json.dumps(r['cross'])} ({time.time()-t0:.0f}s)", flush=True)


if __name__ == "__main__":
    main()
