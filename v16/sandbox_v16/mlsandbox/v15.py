"""Version 15 = v14 on wavelength-matched difference images (matched.py) with the wavelength-matched answer key (realexam6).
Version 12: v11 + ensemble-photometry context (how much do ordinary stars in the
same difference image appear to change / shift).  Data from the *_c rebuilds.
Fully nested leave-patches-out, same protocol as v8-v11.
  python v12.py stage1            # trees (+ CNN if CNN=1) nested opinions -> results/v12/stage1.npz
  python v12.py sweep             # judge sweep"""
import glob, json, os, sys, time
import numpy as np
from sklearn.model_selection import GroupKFold
import common as C, physics as PH, physics2 as P2, ctxpatch as CP, v4, v6, v8, v9
RS = os.path.join(C.HERE, "results", os.environ.get("V12TAG", "v15")); os.makedirs(RS, exist_ok=True)
SYN = ["data_m", "data_cross_m", "data_star_m", "data_star2_m", "data_ast_m", "data_fm2_m"]
_A = None


def load_dir(name):
    parts = []
    keep = os.environ.get("ONLY_FIELDS")
    keep = set(keep.split(",")) if keep else None
    for p in sorted(glob.glob(os.path.join(C.HERE, name, "*.npz"))):
        if keep is not None and name.startswith("realexam6") and os.path.basename(p)[:-4] not in keep: continue
        d = np.load(p); n = len(d["y"])
        parts.append(dict(X=d["X"], stamps=d["stamps"], y=d["y"], kind=d["kind"], src=d["src"], snr=d["inj_snr"],
                          extra=d["extra"], CF=d["CF"], COL=d["COL"], field=np.array([os.path.basename(p)[:-4]] * n)))
    return {k: np.concatenate([q[k] for q in parts]) for k in parts[0]}


def load():
    global _A
    if _A is not None: return _A
    S = [load_dir(d) for d in SYN]
    S = {k: np.concatenate([a[k] for a in S]) for k in S[0]}
    keep = (S["y"] >= 0) & ~np.isin(S["src"], [2, 9, C.SRC["sky_mover"], C.SRC["sky_variable"]])
    S = {k: v[keep] for k, v in S.items()}
    R = load_dir(os.environ.get("REAL_C", "realexam6_m")); R = {k: v[R["y"] >= 0] for k, v in R.items()}
    S["is_real_sky"] = np.zeros(len(S["y"]), bool); R["is_real_sky"] = np.ones(len(R["y"]), bool)
    A = {k: np.concatenate([S[k], R[k]]) for k in S}
    A["Xd"] = np.concatenate([A["X"], v4.derived(A["stamps"]), PH.physics(A["stamps"])], 1).astype(np.float32)
    f = os.path.join(RS, "phys2.npy")
    if os.path.exists(f) and len(np.load(f)) == len(A["y"]): A["P2"] = np.load(f)
    else: A["P2"] = P2.physics2(A["stamps"]); np.save(f, A["P2"])
    _A = A; return A


def feats(A, ctx=True):
    cols, _ = v6.cols_for(False)
    X = [A["Xd"][:, cols], A["P2"]]
    if ctx: X.append(A["CF"])
    if os.environ.get("NOCOL") != "1": X.append(A["COL"])
    return np.column_stack(X).astype(np.float32)


def stage1(use_cnn):
    A = load(); y = A["y"].astype(int); S = ~A["is_real_sky"]; X = feats(A)
    fields = np.array(sorted(set(A["field"])))
    outer = list(GroupKFold(v9.K_OUT).split(fields, groups=fields))
    K = v9.K_OUT
    out = {k: np.zeros((K, len(y))) for k in ("p_in_g", "p_in_c")}
    out.update(p_out_g=np.zeros(len(y)), p_out_c=np.zeros(len(y)))
    t0 = time.time()
    for oi, (tri, tei) in enumerate(outer):
        trf = fields[tri]; te = np.where(np.isin(A["field"], fields[tei]))[0]
        for itr, ite in GroupKFold(v9.K_IN).split(trf, groups=trf):
            a = S & np.isin(A["field"], trf[itr]); b = np.where(np.isin(A["field"], trf[ite]))[0]
            out["p_in_g"][oi, b] = v8.s1_model().fit(X[a], y[a]).predict_proba(X[b])[:, 1]
            if use_cnn: out["p_in_c"][oi, b] = v9.cnn_fit_predict(A, a, b)
        a = S & np.isin(A["field"], trf)
        out["p_out_g"][te] = v8.s1_model().fit(X[a], y[a]).predict_proba(X[te])[:, 1]
        if use_cnn: out["p_out_c"][te] = v9.cnn_fit_predict(A, a, te)
        print(f"outer {oi + 1}/{K} ({time.time() - t0:.0f}s)", flush=True)
    out["outer_test"] = np.array([np.isin(A["field"], fields[tei]) for _, tei in outer])
    np.savez(os.path.join(RS, "stage1.npz"), **out)
    v8.show(v8.evaluate(A, out["p_out_g"], "v12 stage1 trees"))
    if use_cnn: v8.show(v8.evaluate(A, out["p_out_c"], "v12 stage1 CNN"))


def s2_inputs(A, pg, pc, idx, use_cnn):
    cols = [v8.s2_inputs(A, pg[idx], idx), A["P2"][idx], A["CF"][idx]] + ([] if os.environ.get("NOCOL") == "1" else [A["COL"][idx]])
    if use_cnn: cols += [v8.logit(pc[idx])[:, None]]
    return np.column_stack(cols)


def stage2(wr, wg, wo, leaves, use_cnn=False, n_est=300, save=True, seeds=(C.SEED,)):
    A = load(); y = A["y"].astype(int); R = A["is_real_sky"]
    z = np.load(os.path.join(RS, "stage1.npz")); p = np.zeros(len(y))
    for oi in range(v9.K_OUT):
        te = z["outer_test"][oi]; idx = np.where(~te)[0]; tidx = np.where(te)[0]
        w = np.where(R[idx], wr, np.where(np.isin(A["src"][idx], v9.GLITCH), wg, wo))
        Xtr = s2_inputs(A, z["p_in_g"][oi], z["p_in_c"][oi], idx, use_cnn)
        Xte = s2_inputs(A, z["p_out_g"], z["p_out_c"], tidx, use_cnn)
        for s in seeds:
            m = v8.s2_model(leaves); m.set_params(n_estimators=n_est, random_state=s)
            p[tidx] += m.fit(Xtr, y[idx], sample_weight=w).predict_proba(Xte)[:, 1] / len(seeds)
    tag = f"v15_wr{wr:g}_wg{wg:g}_wo{wo:g}_l{leaves}_n{n_est}{'_cnn' if use_cnn else ''}{'_s%d' % len(seeds) if len(seeds) > 1 else ''}"
    r = v8.evaluate(A, p, tag)
    if save: np.save(os.path.join(RS, f"{tag}.npy"), p); json.dump(r, open(os.path.join(RS, f"{tag}.json"), "w"), indent=1)
    v8.show(r); return r, p


if __name__ == "__main__":
    if sys.argv[1] == "stage1":
        stage1(os.environ.get("CNN", "0") == "1")
    elif sys.argv[1] == "probe":
        A = load(); R = A["is_real_sky"]; y = A["y"]
        grp = {"real var": R & (y == 1), "steady": R & (y == 0), "glitch": ~R & np.isin(A["src"], v9.GLITCH),
               "null_band": ~R & (A["src"] == 3), "fm": ~R & np.isin(A["src"], [40, 41]), "sim real": ~R & (y == 1)}
        for j, n in enumerate(CP.CTX):
            print(n.ljust(17), "  ".join(f"{g}: {np.nanmedian(A['CF'][m, j]):.3f}" for g, m in grp.items()))
    else:
        for cfg in [(1000, 1, 1, 7), (3000, 1, 1, 7), (10000, 1, 1, 7), (3000, 2, 1, 7), (10000, 2, 1, 7), (3000, 1, 1, 15)]:
            stage2(*cfg)
