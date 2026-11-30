s=open("build_patch.py").read()
i0=s.index("def noise_model("); i1=s.index("# ---------------------------------------------------------------- detection on matched co-adds")
s=s[:i0]+'''def noise_model(fc, npairs, bright, ordinary, dom):
    """1-sigma of fc per star.  Noise scales as 1/sqrt(n matched pairs), so the reference is z = fc*sqrt(n) of
    ORDINARY stars (most are steady; MAD is robust to the few variables), binned by the star's own brightness
    (Gaia G as flux) within its crowding group (dominance >= 0.5 or not).  sigma = MAD(z)/sqrt(n_star), floor 1 %."""
    n = len(fc)
    nn = np.maximum(np.asarray(npairs, float), 1)
    z = fc * np.sqrt(nn)
    lf = np.log(np.clip(bright, 1e-12, None))
    iso = np.nan_to_num(dom, nan=0.0) >= 0.5
    zs = np.full(n, np.nan)
    for grp in (iso, ~iso):
        ok = np.where(grp & ordinary & np.isfinite(z) & np.isfinite(lf))[0]
        okall = np.where(grp & ordinary & np.isfinite(z))[0]
        g = 1.4826 * np.median(np.abs(z[okall] - np.median(z[okall]))) if len(okall) >= 10 else np.nan
        order = ok[np.argsort(lf[ok])]; L = lf[order]
        for s in np.where(grp & np.isfinite(z))[0]:
            v = None
            if np.isfinite(lf[s]):
                for w in (np.log(1.5), np.log(2.5), np.log(4)):
                    lo, hi = np.searchsorted(L, lf[s] - w), np.searchsorted(L, lf[s] + w)
                    if hi - lo >= 30:
                        v = z[order[lo:hi]]; break
            zs[s] = 1.4826 * np.median(np.abs(v - np.median(v))) if v is not None else g
    if not np.isfinite(zs).any():
        zs[:] = 0.1
    zs = np.where(np.isfinite(zs), zs, np.nanmedian(zs))
    return np.where(np.isfinite(fc), np.maximum(0.01, zs / np.sqrt(nn)), np.nan)


'''+s[i1:]
old='''            sc = {t: noise_model(fc[t], res[t][2], gflux, ordinary & (fA / eA > 3), stars["dom"]) for t in ("A", "B", "all")}'''
new='''            sc = {t: noise_model(fc[t], res[t][1], gflux, ordinary & (fA / eA > 3), stars["dom"]) for t in ("A", "B", "all")}'''
assert old in s; s=s.replace(old,new)
open("build_patch.py","w").write(s)
t=open("fp_check.py").read()
t=t.replace('sc = B.noise_model(fc, res["A"][2], gflux, ordinary & (fA / eA > 3), st["dom"])','sc = B.noise_model(fc, res["A"][1], gflux, ordinary & (fA / eA > 3), st["dom"])')
open("fp_check.py","w").write(t); print("ok")
