"""SPHEREx-Lens real/bogus v17a — data-centric fixes on the surviving v16 datasets.

Same protocol as v16 (nested leave-patches-out, GroupKFold 6 outer x 3 inner, judge = 5 seeds),
so numbers are directly comparable with v16's no-CNN website model. New in v17a (report IDs):
  C2  bright_star_gmag cap (16.0) -> NaN + flag
  E4  explicit missing-value indicators
  A5  simulated PSF-fit / noise-estimate failures at the real-sky rate (both classes alike)
  M1  three stage-1 experts (all / movers / brightness changes) instead of one
  M2  domain weights: simulated rows weighted by how real-sky-like they look (fold-internal)
  L3  soft weights on real-sky labels from the measured change
  M4  threshold for a steady false-alarm budget, cross-fitted across outer folds
  M5  Platt calibration, cross-fitted
  M6  patch-bootstrap 95% intervals on every real-sky metric
Usage:  python v17a.py run [--no-m2] [--no-a5] [--no-m1] [--tag NAME]
"""
import argparse, glob, json, os, sys, time
import numpy as np
import lightgbm as lgb
from sklearn.model_selection import GroupKFold
from sklearn.linear_model import LogisticRegression

SB = r"C:/Users/User/spherex-ml/v16/sandbox_v16/mlsandbox"
sys.path.insert(0, SB)
import physics as PH, physics2 as P2  # noqa: E402  (numpy-only modules from the v16 sandbox)

OUT = os.path.dirname(os.path.abspath(__file__))
SEED = 20261114
NJ = int(os.environ.get("NJ", 6))
SYN = ["data_m", "data_cross_m", "data_star_m", "data_star2_m", "data_ast_m", "data_fm2_m"]
FN = ("snr", "snr_minus", "fwhm_ratio", "ellipticity", "psf_chi2", "dipole_symmetry", "dipole_sep_px", "kind_dipole",
      "kind_monopole", "kind_monopole_negative", "bright_star_dist_arcsec", "bright_star_gmag", "masked_frac",
      "noise_ratio", "exposure_quality", "n_pairs_seen", "colour_cross_detector", "spec_ch4", "spec_h2o",
      "spec_nir_slope", "abs_ecl_lat_deg", "asteroid_match")
USED16 = ["snr", "snr_minus", "fwhm_ratio", "ellipticity", "psf_chi2", "dipole_symmetry", "dipole_sep_px", "kind_dipole",
          "kind_monopole", "kind_monopole_negative", "bright_star_dist_arcsec", "bright_star_gmag", "masked_frac",
          "noise_ratio", "exposure_quality", "abs_ecl_lat_deg"]
GLITCH = [1, 3, 40, 41]
MOVE_SRC = [12, 15, 30]          # star_move x2, realistic asteroid-like
VAR_SRC = [11, 13, 14, 16]       # star-anchored variability
INJ_SRC = [0, 8, 10]             # generic injections (kind decides mover vs brightness change)
K_OUT, K_IN = 6, 3
WR, WG, WO, LEAVES, SEEDS = 3000.0, 2.0, 1.0, 7, (1, 2, 3, 4, 5)


def derived(stamps):  # copied verbatim from v16 sandbox v4.derived
    v = 3.0 * np.sinh(stamps.astype(np.float32))
    c = slice(8, 13)
    fa = v[:, 0, c, c].sum((1, 2)); fb = v[:, 1, c, c].sum((1, 2))
    d = v[:, 2, c, c].sum((1, 2))
    return np.column_stack([fa, fb, (fb - fa) / np.maximum(np.abs(fa), 1.0), (fb - fa) / np.maximum(np.abs(fb), 1.0),
                            np.log10(1 + np.abs(fa)), np.log10(1 + np.abs(fb)), d]).astype(np.float32)


def load_dir(d, keep_unlabelled=False):
    parts = []
    for p in sorted(glob.glob(os.path.join(SB, d, "*.npz"))):
        z = np.load(p); n = len(z["y"])
        parts.append({k: z[k] for k in ("X", "stamps", "y", "kind", "src", "extra", "CF", "COL")}
                     | {"field": np.array([os.path.basename(p)[:-4]] * n), "sw": np.ones(n, np.float32)})
    A = {k: np.concatenate([q[k] for q in parts]) for k in parts[0]}
    if not keep_unlabelled:
        A = {k: v[A["y"] >= 0] for k, v in A.items()}
    return A


def load_real(a, d=None):
    """Real-sky exam. v16: realexam6p_m. v17b: Track 2's realexam7 (catalogued_quiet -> 0 with --quiet-neg;
    soft label weight taken from Track 2's 'weight')."""
    d = d or a.real_dir
    if d == "realexam6p_m":
        return load_dir(d, keep_unlabelled=True)
    parts = []
    for p in sorted(glob.glob(os.path.join(d, "*.npz"))):
        z = np.load(p, allow_pickle=True); n = len(z["y"])
        if n == 0: continue
        q = {k: z[k] for k in ("X", "stamps", "y", "kind", "src", "extra", "CF", "COL")}
        q["y"] = q["y"].copy()
        if "label4" in z.files:
            if a.quiet_neg: q["y"][z["label4"] == "catalogued_quiet"] = 0
            q["src"] = np.where(z["label4"] == "changed_real", 21, np.where(q["y"] == 0, 26, 25)).astype(np.int8)
            q["extra"] = z["fc_A"].astype(np.float32)
        q["sw"] = np.ones(n, np.float32)
        if "star_uid" in z.files and a.star_weight:
            su = z["star_uid"].astype(str); lab = q["y"] >= 0
            u, inv, cnt = np.unique(su[lab], return_inverse=True, return_counts=True)
            q["sw"][np.where(lab)[0]] = 1.0 / np.sqrt(cnt[inv])
        q["field"] = np.array([os.path.basename(p)[:-4]] * n)
        parts.append(q)
    return {k: np.concatenate([q[k] for q in parts]) for k in parts[0]}


def block(A):
    """Feature matrix + names (v16 feature set, plus C2/E4 columns)."""
    X = A["X"].astype(np.float32).copy()
    gi = FN.index("bright_star_gmag")
    cap = np.isfinite(X[:, gi]) & (X[:, gi] >= 15.999)
    X[cap, gi] = np.nan                                                    # C2
    base = X[:, [FN.index(n) for n in USED16]]
    miss = np.column_stack([~np.isfinite(X[:, FN.index(n)]) for n in ("fwhm_ratio", "psf_chi2", "noise_ratio", "snr_minus")]
                           + [~np.isfinite(A["COL"][:, 0]), cap]).astype(np.float32)    # E4
    cols = [base, A["DER"], A["PH"], A["P2"], A["CF"], A["COL"], miss]
    names = (USED16 + [f"der{i}" for i in range(7)] + list(PH.PHYS) + [f"p2_{i}" for i in range(A["P2"].shape[1])]
             + [f"ctx{i}" for i in range(10)] + [f"col{i}" for i in range(9)]
             + ["miss_fwhm", "miss_psfchi2", "miss_noise", "miss_snrminus", "miss_colour", "gmag_capped"])
    return np.column_stack(cols).astype(np.float32), names


def add_stamp_feats(A):
    A["DER"] = derived(A["stamps"]); A["PH"] = PH.physics(A["stamps"]).astype(np.float32)
    A["P2"] = P2.physics2(A["stamps"]).astype(np.float32)
    return A


def augment_a5(A, S, rng, on=True):
    """A5: blank PSF-fit features on ~10.6% and noise_ratio on ~12.2% of simulated rows (real-sky rates),
    independent of the label, so missingness stops marking 'real sky'."""
    if not on: return A
    X = A["X"].copy(); idx = np.where(S)[0]
    a = idx[rng.random(len(idx)) < 0.106]
    for n in ("fwhm_ratio", "ellipticity", "psf_chi2"): X[a, FN.index(n)] = np.nan
    b = idx[rng.random(len(idx)) < 0.122]; X[b, FN.index("noise_ratio")] = np.nan
    A["X"] = X; return A


def lgbm(n=500, leaves=31, seed=SEED):
    return lgb.LGBMClassifier(verbose=-1, random_state=seed, n_estimators=n, learning_rate=0.04, num_leaves=leaves,
                              min_child_samples=20, subsample=0.8, subsample_freq=1, colsample_bytree=0.8,
                              reg_lambda=1.0, n_jobs=NJ)


def judge(seed):
    return lgb.LGBMClassifier(verbose=-1, random_state=seed, n_estimators=300, learning_rate=0.03, num_leaves=LEAVES,
                              min_child_samples=10, subsample=0.8, subsample_freq=1, colsample_bytree=0.8,
                              reg_lambda=3.0, n_jobs=NJ)


def logit(p):
    p = np.clip(p, 1e-5, 1 - 1e-5); return np.log(p / (1 - p))


def domain_weights(F, S, real_pool, train_fields, field, on=True):
    """M2: odds that a simulated row is real-sky, from a classifier on training patches only."""
    w = np.ones(len(F), np.float32)
    if not on: return w
    s = np.where(S & np.isin(field, train_fields))[0]
    r = np.where(real_pool & np.isin(field, train_fields))[0]
    rng = np.random.default_rng(SEED); s_fit = rng.choice(s, min(len(s), 12 * len(r)), replace=False)
    Xd = np.vstack([F[s_fit], F[r]]); yd = np.r_[np.zeros(len(s_fit)), np.ones(len(r))]
    m = lgb.LGBMClassifier(verbose=-1, n_estimators=200, learning_rate=0.05, num_leaves=15, min_child_samples=40,
                           subsample=0.8, subsample_freq=1, colsample_bytree=0.8, n_jobs=NJ, random_state=SEED)
    m.fit(Xd, yd)
    sim_all = np.where(S)[0]
    p = np.clip(m.predict_proba(F[sim_all])[:, 1], 1e-4, 1 - 1e-4)
    odds = p / (1 - p); odds = np.clip(odds / np.median(odds), 0.2, 5.0)
    w[sim_all] = odds
    return w


def experts(use_m1):
    return ["all", "move", "var"] if use_m1 else ["all"]


def expert_mask(name, A, S):
    y = A["y"]; src = A["src"]; kind = A["kind"]
    if name == "all": return S
    if name == "move":
        pos = np.isin(src, MOVE_SRC) | (np.isin(src, INJ_SRC) & (kind == 0))
    else:
        pos = np.isin(src, VAR_SRC) | (np.isin(src, INJ_SRC) & (kind != 0))
    return S & ((y == 0) | ((y == 1) & pos))


def balance(w, y, m):
    """Keep each class's total weight inside mask m equal to its unweighted count."""
    w = w.copy()
    for c in (0, 1):
        k = m & (y == c)
        if k.any(): w[k] *= k.sum() / w[k].sum()
    return w


def soft_real(A, R):
    """L3: real-sky label weight from the measured change (extra = frac change); times per-star weight (C4)."""
    fc = np.abs(np.nan_to_num(A["extra"], nan=0.0)); y = A["y"]
    f = np.ones(len(y), np.float32) * A.get("sw", np.ones(len(y), np.float32))
    pos = R & (y == 1); f[pos] = np.clip(fc[pos] / 0.15, 0.6, 1.5)
    st = R & (y == 0); f[st] = np.clip(1.5 - fc[st] / 0.03, 0.6, 1.5)
    return f


def s2_inputs(F, names, P, idx):
    keep = [i for i, n in enumerate(names) if not n.startswith("p2_") or True]
    return np.column_stack([logit(P[k][idx])[:, None] for k in sorted(P)] + [F[idx][:, keep]]).astype(np.float32)


def ece(y, p, bins=10):
    e = 0.0; edges = np.linspace(0, 1, bins + 1)
    for a, b in zip(edges[:-1], edges[1:]):
        m = (p >= a) & ((p < b) if b < 1 else (p <= b))
        if m.any(): e += m.mean() * abs(p[m].mean() - y[m].mean())
    return float(e)


def boot_ci(field, hit, n=2000, seed=0):
    """M6: patch-bootstrap 95% interval for a rate (resample patches with replacement)."""
    u = np.unique(field)
    if len(u) == 0: return (None, None)
    rng = np.random.default_rng(seed); vals = []
    idx_by = {f: np.where(field == f)[0] for f in u}
    for _ in range(n):
        pick = rng.choice(u, len(u), replace=True)
        ii = np.concatenate([idx_by[f] for f in pick])
        vals.append(hit[ii].mean())
    return (float(np.percentile(vals, 2.5)), float(np.percentile(vals, 97.5)))


def wilson(k, n, z=1.96):
    if n == 0: return (None, None)
    p = k / n; c = (p + z * z / (2 * n)) / (1 + z * z / n)
    h = z * np.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return (float(c - h), float(c + h))


def metrics(A, R, S, p, thr):
    y = A["y"].astype(int); src = A["src"]; pr = p >= thr; f = A["field"]
    var = R & (y == 1); st = R & (y == 0)
    out = {}
    def rate(mask, name):
        k, n = int(pr[mask].sum()), int(mask.sum())
        out[name] = {"rate": k / n if n else None, "k": k, "n": n, "wilson": wilson(k, n),
                     "patch_boot": boot_ci(f[mask], pr[mask].astype(float)) if n else (None, None)}
    rate(var, "real_variables_caught"); rate(R & (src == 21), "gaia_var_caught"); rate(R & (src == 22), "vsx_caught")
    rate(st, "fa_steady"); rate(S & (src == 30), "realistic_asteroids_caught")
    rate(S & np.isin(src, GLITCH), "fa_glitch_all"); rate(S & (y == 1), "sim_real_caught")
    out["ece_real_sky"] = ece(y[R], p[R])
    return out


def run(a):
    t0 = time.time(); rng = np.random.default_rng(SEED)
    Ss = [load_dir(d) for d in SYN]
    Sd = {k: np.concatenate([q[k] for q in Ss]) for k in Ss[0]}
    keep = (Sd["y"] >= 0) & ~np.isin(Sd["src"], [2, 9, 4, 5])
    Sd = {k: v[keep] for k, v in Sd.items()}
    Rall = load_real(a)
    parts = [Sd, Rall]
    if a.cross_score:                                 # evaluation-only rows: scored leave-patches-out, never trained on
        X7 = load_real(a, a.cross_score); X7 = {k: v[X7["y"] >= 0] for k, v in X7.items()}
        X7["field"] = np.array([f for f in X7["field"]]); parts.append(X7)
    A = {k: np.concatenate([q[k] for q in parts]) for k in Sd}
    nS = len(Sd["y"]); nR = len(Rall["y"])
    S = np.zeros(len(A["y"]), bool); S[:nS] = True
    EV = np.zeros(len(A["y"]), bool); EV[nS + nR:] = True
    real_pool = ~S & ~EV                             # labelled + unlabelled real rows (domain weights only)
    R = real_pool & (A["y"] >= 0)                    # labelled real rows (train judge + evaluate)
    print(f"rows: sim {S.sum()}  real labelled {R.sum()}  real unlabelled {(real_pool & ~R).sum()}", flush=True)
    A = add_stamp_feats(A)
    A = augment_a5(A, S, rng, on=not a.no_a5)
    F, names = block(A)
    y = A["y"].astype(int); field = A["field"]
    use = S | R                                       # rows that carry labels
    soft = soft_real(A, R)
    fields = np.array(sorted(set(field[use])))
    outer = list(GroupKFold(K_OUT).split(fields, groups=fields))
    EX = experts(not a.no_m1)
    p_out = {e: np.zeros(len(y)) for e in EX}
    p_in = {e: np.zeros((K_OUT, len(y))) for e in EX}
    judge_p = np.zeros(len(y)); W_dom = {}
    for oi, (tri, tei) in enumerate(outer):
        trf, tef = fields[tri], fields[tei]
        te = np.where((use | EV) & np.isin(field, tef))[0]
        wd = domain_weights(F, S, real_pool, trf, field, on=not a.no_m2); W_dom[oi] = wd
        for e in EX:
            m_e = expert_mask(e, A, S)
            for itr, ite in GroupKFold(K_IN).split(trf, groups=trf):
                tr = m_e & np.isin(field, trf[itr]); ev = np.where(use & np.isin(field, trf[ite]))[0]
                w = balance(wd, y, tr)
                p_in[e][oi, ev] = lgbm().fit(F[tr], y[tr], sample_weight=w[tr]).predict_proba(F[ev])[:, 1]
            tr = m_e & np.isin(field, trf); w = balance(wd, y, tr)
            p_out[e][te] = lgbm().fit(F[tr], y[tr], sample_weight=w[tr]).predict_proba(F[te])[:, 1]
        # judge on training-patch rows using inner (honest) opinions
        idx = np.where(use & np.isin(field, trf))[0]
        w = np.where(R[idx], WR * soft[idx], np.where(np.isin(A["src"][idx], GLITCH), WG, WO) * wd[idx])
        Xtr = s2_inputs(F, names, {e: p_in[e][oi] for e in EX}, idx)
        Xte = s2_inputs(F, names, p_out, te)
        for s in SEEDS:
            judge_p[te] += judge(s).fit(Xtr, y[idx], sample_weight=w).predict_proba(Xte)[:, 1] / len(SEEDS)
        print(f"outer {oi + 1}/{K_OUT} done ({time.time() - t0:.0f}s)", flush=True)

    # M4 + M5, cross-fitted across outer folds (each fold's threshold/calibrator learned on the other folds)
    fold_of = np.full(len(y), -1)
    for oi, (_, tei) in enumerate(outer): fold_of[use & np.isin(field, fields[tei])] = oi
    thr_cf = np.full(len(y), 0.5); p_cal = judge_p.copy()
    for oi in range(K_OUT):
        other = R & (fold_of != oi) & (fold_of >= 0); this = use & (fold_of == oi)
        st = other & (y == 0)
        cand = np.linspace(0.05, 0.95, 91)
        ok = [t for t in cand if (judge_p[st] >= t).mean() <= 0.02]
        thr_cf[this] = min(ok) if ok else 0.5
        lr = LogisticRegression(C=1.0).fit(logit(judge_p[other])[:, None], y[other])
        p_cal[this] = lr.predict_proba(logit(judge_p[this])[:, None])[:, 1]

    xs = {}
    if a.cross_score:
        ye = y[EV]; pe = judge_p[EV]
        xs = {"changed_caught": [int((pe[ye == 1] >= .5).sum()), int((ye == 1).sum())],
              "fa_negatives": [int((pe[ye == 0] >= .5).sum()), int((ye == 0).sum())], "ece": ece(ye, pe)}
        print("CROSS-SCORE leave-patches-out:", xs, flush=True)
    res = {"tag": a.tag, "cross_score": xs, "config": {"M1": not a.no_m1, "M2": not a.no_m2, "A5": not a.no_a5, "WR": WR},
           "at_0.5": metrics(A, R, S, judge_p, 0.5),
           "at_budget_threshold": metrics(A, R, S, judge_p, thr_cf),
           "thresholds_per_fold": sorted(set(np.round(thr_cf[use], 3).tolist())),
           "ece_platt_real_sky": ece(y[R], p_cal[R]), "elapsed_s": round(time.time() - t0)}
    os.makedirs(os.path.join(OUT, "results"), exist_ok=True)
    np.savez(os.path.join(OUT, "results", f"{a.tag}_oof.npz"), judge_p=judge_p, p_cal=p_cal, thr=thr_cf,
             **{f"p_out_{e}": p_out[e] for e in EX}, **{f"p_in_{e}": p_in[e] for e in EX}, field=field, y=y, src=A["src"], R=R, S=S)
    json.dump(res, open(os.path.join(OUT, "results", f"{a.tag}.json"), "w"), indent=1)

    # final model on everything -> asteroid exam (as v16's score_new.py did)
    wd = domain_weights(F, S, real_pool, fields, field, on=not a.no_m2)
    final1 = {}
    for e in EX:
        m_e = expert_mask(e, A, S); w = balance(wd, y, m_e)
        final1[e] = lgbm().fit(F[m_e], y[m_e], sample_weight=w[m_e])
    idx = np.where(use)[0]
    w = np.where(R[idx], WR * soft[idx], np.where(np.isin(A["src"][idx], GLITCH), WG, WO) * wd[idx])
    Xj = s2_inputs(F, names, p_out, idx)
    judges = [judge(s).fit(Xj, y[idx], sample_weight=w) for s in SEEDS]
    lr_all = LogisticRegression(C=1.0).fit(logit(judge_p[R])[:, None], y[R])
    st = R & (y == 0); ok = [t for t in np.linspace(0.05, 0.95, 91) if (judge_p[st] >= t).mean() <= 0.02]
    thr_all = min(ok) if ok else 0.5
    import joblib
    os.makedirs(os.path.join(OUT, "models"), exist_ok=True)
    joblib.dump({"experts": final1, "judges": judges, "feature_names": names, "expert_order": sorted(EX),
                 "platt_real_variable": lr_all, "threshold_steady_budget_2pct": thr_all,
                 "config": res["config"], "real_dir": a.real_dir, "quiet_neg": a.quiet_neg,
                 "note": "score = mean judge P(real); calibrated variable score = platt_real_variable on logit(score)"},
                os.path.join(OUT, "models", f"{a.tag}.joblib"), compress=3)
    N = add_stamp_feats(load_dir("realexam_ast_no19_k"))
    FN_, _ = block(N)
    Pn = {e: final1[e].predict_proba(FN_)[:, 1] for e in EX}
    pn = np.mean([m.predict_proba(s2_inputs(FN_, names, Pn, np.arange(len(N["y"]))))[:, 1] for m in judges], 0)
    ast = N["src"] == 20; stn = N["y"] == 0
    def r(mask, t):
        k, n = int((pn[mask] >= t).sum()), int(mask.sum())
        return {"k": k, "n": n, "rate": k / n, "wilson": wilson(k, n), "patch_boot": boot_ci(N["field"][mask], (pn[mask] >= t).astype(float))}
    res["asteroid_exam"] = {"at_0.5": {"asteroids": r(ast, .5), "steady_fa": r(stn, .5)},
                            "at_budget_threshold": {"thr": thr_all, "asteroids": r(ast, thr_all), "steady_fa": r(stn, thr_all)},
                            "ece": ece(N["y"].astype(int), pn),
                            "ece_platt": ece(N["y"].astype(int), lr_all.predict_proba(logit(pn)[:, None])[:, 1])}
    np.save(os.path.join(OUT, "results", f"{a.tag}_astexam.npy"), pn)
    # extra exams scored by the final model (labels never used in training here unless it is the training exam)
    res["extra_exams"] = {}
    for d in a.score:
        E = load_real(a, d); E = {k: v[E["y"] >= 0] for k, v in E.items()}
        E = add_stamp_feats(E); FE, _ = block(E)
        Pe = {e: final1[e].predict_proba(FE)[:, 1] for e in EX}
        pe = np.mean([m.predict_proba(s2_inputs(FE, names, Pe, np.arange(len(E["y"]))))[:, 1] for m in judges], 0)
        ye = E["y"].astype(int)
        def rr(mask, t=0.5):
            k, n = int((pe[mask] >= t).sum()), int(mask.sum())
            return {"k": k, "n": n, "rate": (k / n if n else None), "wilson": wilson(k, n)}
        res["extra_exams"][d] = {"changed_caught": rr(ye == 1), "fa_negatives": rr(ye == 0), "ece": ece(ye, pe)}
        np.save(os.path.join(OUT, "results", f"{a.tag}_score_{os.path.basename(d.rstrip('/'))}.npy"), pe)
    json.dump(res, open(os.path.join(OUT, "results", f"{a.tag}.json"), "w"), indent=1)
    print(json.dumps(res, indent=1), flush=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd"); ap.add_argument("--tag", default="v17a")
    ap.add_argument("--no-m1", action="store_true"); ap.add_argument("--no-m2", action="store_true")
    ap.add_argument("--no-a5", action="store_true")
    ap.add_argument("--real-dir", default="realexam6p_m")
    ap.add_argument("--quiet-neg", action="store_true")
    ap.add_argument("--score", nargs="*", default=[])
    ap.add_argument("--cross-score", default="")
    ap.add_argument("--star-weight", action="store_true")
    run(ap.parse_args())
