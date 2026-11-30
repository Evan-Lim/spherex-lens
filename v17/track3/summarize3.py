"""Counts, V distribution, and feature-distribution parity of astexam7 vs the v16 asteroid exam -> SUMMARY data."""
import glob
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
OLD = r"C:\Users\User\spherex-ml\v16\sandbox_v16\mlsandbox\realexam_ast_no19_k"
FN = ("snr", "snr_minus", "fwhm_ratio", "ellipticity", "psf_chi2", "dipole_symmetry", "dipole_sep_px", "kind_dipole",
      "kind_monopole", "kind_monopole_negative", "bright_star_dist_arcsec", "bright_star_gmag", "masked_frac", "noise_ratio",
      "exposure_quality", "n_pairs_seen", "colour_cross_detector", "spec_ch4", "spec_h2o", "spec_nir_slope",
      "abs_ecl_lat_deg", "asteroid_match")
CTX = ("ens_n", "ens_alpha_med", "ens_alpha_sd", "alpha_z", "ens_shift", "shift_proj", "shift_cos", "ens_r2flux_med",
       "r2flux_rel", "ens_alpha_absq90")
COL = ("bprp", "g_w1", "star_sep", "dominance", "col_slope", "col_expected", "frac_raw", "frac_colcorr", "z_col")


def load(pattern, extra=()):
    P = []
    for p in sorted(glob.glob(pattern)):
        z = np.load(p, allow_pickle=False)
        n = len(z["y"])
        d = {k: z[k] for k in ("X", "CF", "COL", "y", "src", "kind")}
        for k in extra:
            if k in z.files:
                d[k] = z[k]
        d["field"] = np.array([os.path.basename(p)[:-4]] * n)
        if "group" in z.files:
            d["group"] = np.array([str(z["group"])] * n)
        P.append(d)
    keys = set.intersection(*[set(d) for d in P])
    return {k: np.concatenate([d[k] for d in P]) for k in keys}


def ks(a, b):
    a, b = a[np.isfinite(a)], b[np.isfinite(b)]
    if len(a) < 5 or len(b) < 5:
        return None
    x = np.sort(np.r_[a, b])
    return float(np.max(np.abs(np.searchsorted(np.sort(a), x, "right") / len(a) - np.searchsorted(np.sort(b), x, "right") / len(b))))


def main():
    N = load(os.path.join(HERE, "astexam7", "*.npz"), extra=("vmag", "rate_arcsec_per_hr", "ast_sep_arcsec", "ra", "dec"))
    O = load(os.path.join(OLD, "*.npz"))
    out = {}
    src, y = N["src"], N["y"]
    out["fields"] = int(len(set(N["field"]))); out["frame_pairs"] = int(len(set(N["group"])))
    out["detections"] = int(len(y))
    out["by_src"] = {str(k): int((src == k).sum()) for k in np.unique(src)}
    ast = (src == 20)
    v = N["vmag"][ast]
    out["asteroids"] = int(ast.sum())
    out["asteroids_by_V"] = {"<17": int((v < 17).sum()), "17-19": int(((v >= 17) & (v < 19)).sum()),
                             "19-20.5": int(((v >= 19) & (v <= 20.5)).sum())}
    out["asteroid_kinds"] = {str(k): int((N["kind"][ast] == k).sum()) for k in range(4)}
    out["asteroid_snr_p5_50_95"] = np.round(np.nanpercentile(N["X"][ast, 0], [5, 50, 95]), 1).tolist() if ast.any() else None
    out["asteroid_snr_by_V"] = {b: (np.round(np.nanmedian(N["X"][ast][m, 0]), 1).item() if m.any() else None)
                                for b, m in (("<17", v < 17), ("17-19", (v >= 17) & (v < 19)), ("19-20.5", v >= 19))}
    out["asteroid_rate_p5_50_95"] = np.round(np.nanpercentile(N["rate_arcsec_per_hr"][ast], [5, 50, 95]), 1).tolist() if ast.any() else None
    out["steady"] = int((src == 26).sum())
    out["unlabelled"] = int((y < 0).sum())
    out["ecliptic_lat_abs_p50_p95"] = np.round(np.nanpercentile(N["X"][:, FN.index("abs_ecl_lat_deg")], [50, 95]), 2).tolist()
    par = {}
    for blk, names in (("X", FN), ("CF", CTX), ("COL", COL)):
        for j, nm in enumerate(names):
            k = ks(N[blk][:, j].astype(float), O[blk][:, j].astype(float))
            if k is not None:
                par[f"{blk}.{nm}"] = round(k, 3)
    out["ks_new_vs_v16_astexam_all_rows"] = par
    # same comparison restricted to asteroid rows (the class the exam is about)
    pa = {}
    for blk, names in (("X", FN), ("CF", CTX), ("COL", COL)):
        for j, nm in enumerate(names):
            k = ks(N[blk][ast, j].astype(float), O[blk][O["src"] == 20, j].astype(float))
            if k is not None:
                pa[f"{blk}.{nm}"] = round(k, 3)
    out["ks_asteroid_rows"] = pa
    out["missing_share_new_vs_old"] = {f"X.{nm}": [round(float(np.isnan(N['X'][:, j]).mean()), 3), round(float(np.isnan(O['X'][:, j]).mean()), 3)]
                                       for j, nm in enumerate(FN)}
    json.dump(out, open(os.path.join(HERE, "summary.json"), "w"), indent=1)
    print(json.dumps({k: v for k, v in out.items() if not k.startswith(("ks_", "missing"))}, indent=1))
    worst = sorted(par.items(), key=lambda t: -t[1])[:8]
    print("largest KS (all rows):", worst)
    print("largest KS (asteroid rows):", sorted(pa.items(), key=lambda t: -t[1])[:8])


if __name__ == "__main__":
    main()
