"""Score NEW patches (never used in training) with a final v15 fitted on everything:
stage 1 (trees, and CNN if CNN=1) on all simulated rows; the judge on all rows, using the
out-of-fold stage-1 opinions already in results/<tag>/stage1.npz (so it learned from honest
opinions, exactly as in the nested evaluation).
  python score_new.py <exam_dir> [<exam_dir> ...]"""
import os, sys, json
import numpy as np
import common as C, v8, v9, v15 as V
WR, WG, WO, LEAVES, SEEDS = int(os.environ.get('WR', 3000)), 2, 1, 7, (1, 2, 3, 4, 5)
USE_CNN = os.environ.get("CNN", "1") == "1"
A = V.load(); y = A["y"].astype(int); S = ~A["is_real_sky"]; R = A["is_real_sky"]
X = V.feats(A)
z = np.load(os.path.join(V.RS, "stage1.npz"))
print("fit stage 1 on all simulated rows", flush=True)
m1 = v8.s1_model().fit(X[S], y[S])
idx = np.arange(len(y))
w = np.where(R, WR, np.where(np.isin(A["src"], v9.GLITCH), WG, WO))
Xj = V.s2_inputs(A, z["p_out_g"], z["p_out_c"], idx, USE_CNN)
judges = []
for s in SEEDS:
    m = v8.s2_model(LEAVES); m.set_params(n_estimators=300, random_state=s); judges.append(m.fit(Xj, y, sample_weight=w))
for d in sys.argv[1:]:
    N = V.load_dir(d); N = {k: v[N["y"] >= 0] for k, v in N.items()}
    import v4, physics as PH, physics2 as P2
    N["Xd"] = np.concatenate([N["X"], v4.derived(N["stamps"]), PH.physics(N["stamps"])], 1).astype(np.float32)
    N["P2"] = P2.physics2(N["stamps"])
    Xn = V.feats(N); pg = m1.predict_proba(Xn)[:, 1]
    pc = v9.cnn_fit_predict(dict(A, Xd=np.concatenate([A["Xd"], N["Xd"]]), stamps=np.concatenate([A["stamps"], N["stamps"]]),
                                 y=np.concatenate([A["y"], N["y"]])),
                            np.r_[S, np.zeros(len(N["y"]), bool)], np.arange(len(y), len(y) + len(N["y"]))) if USE_CNN else np.zeros(len(N["y"]))
    Xs = V.s2_inputs(N, pg, pc, np.arange(len(N["y"])), USE_CNN)
    p = np.mean([m.predict_proba(Xs)[:, 1] for m in judges], 0)
    np.save(os.path.join(V.RS, f"new_{os.path.basename(d)}.npy"), p)
    src = N["src"]; yy = N["y"]
    res = {"n": int(len(yy))}
    for name, code in (("asteroid", 20), ("gaia_var", 21), ("vsx", 22)):
        m = src == code
        if m.any(): res[name] = f"{int((p[m] >= .5).sum())}/{int(m.sum())} = {np.mean(p[m] >= .5):.3f}"
    m = yy == 0
    if m.any(): res["steady_FA"] = f"{int((p[m] >= .5).sum())}/{int(m.sum())} = {np.mean(p[m] >= .5):.3f}"
    res["ECE"] = round(float(C.ece(yy, p)), 3)
    print(d, json.dumps(res), flush=True)
