s=open("build_patch.py").read()
i0=s.index("def noise_model("); i1=s.index("# ---------------------------------------------------------------- detection on matched co-adds")
s=s[:i0]+'''def noise_model(fc, npairs, bright, ordinary, dom):
    """1-sigma of fc per star: robust spread (MAD) of fc among ORDINARY stars of similar own brightness
    (Gaia G as flux; bins widen 1.5x->2.5x->4x until >= 30 stars) in the same crowding group (dominance >= 0.5
    or not).  Not scaled by 1/sqrt(n pairs): matched-pair ratios of one star are correlated (crowding, position,
    pointing), and scaling raised the false-change rate on ordinary stars from ~1-3 % to 8-19 % (fp_check.py).
    Floor 1 %.  npairs is accepted for interface stability."""
    n = len(fc)
    lf = np.log(np.clip(bright, 1e-12, None))
    iso = np.nan_to_num(dom, nan=0.0) >= 0.5
    out = np.full(n, np.nan)
    for grp in (iso, ~iso):
        okall = np.where(grp & ordinary & np.isfinite(fc))[0]
        g = 1.4826 * np.median(np.abs(fc[okall] - np.median(fc[okall]))) if len(okall) >= 10 else 0.10
        ok = okall[np.isfinite(lf[okall])]
        order = ok[np.argsort(lf[ok])]; L = lf[order]
        for s in np.where(grp & np.isfinite(fc))[0]:
            v = None
            if np.isfinite(lf[s]):
                for w in (np.log(1.5), np.log(2.5), np.log(4)):
                    lo, hi = np.searchsorted(L, lf[s] - w), np.searchsorted(L, lf[s] + w)
                    if hi - lo >= 30:
                        v = fc[order[lo:hi]]; break
            out[s] = max(0.01, 1.4826 * np.median(np.abs(v - np.median(v)))) if v is not None else max(0.01, g)
    return out


'''+s[i1:]
open("build_patch.py","w").write(s); print("ok")
