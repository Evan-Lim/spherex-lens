s=open("build_patch.py").read()
# 1) pair_ratio also returns per-star error of the median ratio
old='''            if v:
                rat[s] = np.median(v); npr[s] = len(v)
        out[tag] = (rat, npr)
    return out'''
new='''            if v:
                rat[s] = np.median(v); npr[s] = len(v)
                if len(v) >= 3:
                    err[s] = 1.2533 * 1.4826 * np.median(np.abs(np.array(v) - rat[s])) / np.sqrt(len(v)) / max(abs(rat[s]), 1e-6)
        out[tag] = (rat, npr, err)
    return out'''
assert old in s; s=s.replace(old,new)
s=s.replace('''        rat = np.full(n, np.nan); npr = np.zeros(n, int)
        for s in range(n):''','''        rat = np.full(n, np.nan); npr = np.zeros(n, int); err = np.full(n, np.nan)
        for s in range(n):''')
# 2) noise model function
old='''# ---------------------------------------------------------------- detection on matched co-adds'''
new='''def noise_model(fc, rerr, fA, ordinary):
    """Per-star 1-sigma of fc: brightness-binned robust spread of ALL ordinary stars (most are steady, so the
    MAD measures noise incl. crowding), in quadrature with the star's own ratio error.  Floor 1 %."""
    n = len(fc)
    lf = np.log(np.clip(fA, 1e-12, None))
    ok = np.where(ordinary & np.isfinite(fc) & np.isfinite(lf))[0]
    out = np.full(n, np.nan)
    if len(ok) < 5:
        base = np.full(n, 0.05)
    else:
        g = 1.4826 * np.median(np.abs(fc[ok] - np.median(fc[ok])))
        order = ok[np.argsort(lf[ok])]; L = lf[order]
        base = np.full(n, g)
        for s in np.where(np.isfinite(fc) & np.isfinite(lf))[0]:
            for w in (np.log(1.5), np.log(2.5), np.log(4)):
                lo, hi = np.searchsorted(L, lf[s] - w), np.searchsorted(L, lf[s] + w)
                if hi - lo >= 30:
                    v = fc[order[lo:hi]]
                    base[s] = 1.4826 * np.median(np.abs(v - np.median(v))); break
    e = np.where(np.isfinite(rerr), rerr, 0.0)
    out = np.where(np.isfinite(fc), np.maximum(0.01, np.sqrt(base ** 2 + e ** 2)), np.nan)
    return out


# ---------------------------------------------------------------- detection on matched co-adds'''
assert old in s; s=s.replace(old,new)
# 3) replace old scatter block
i0=s.index("            # scatter: ordinary stars of similar brightness (factor 3), per half")
i1=s.index("            meas[(va, vb)] = (fc, sc, res)")
s=s[:i0]+'''            # noise: all ordinary stars of similar brightness + the star's own ratio error, per half
            ordinary = (~stars["near_var"]) & (~stars["is_var"]) & (res["all"][1] >= 2)
            sc = {t: noise_model(fc[t], res[t][2], fA, ordinary) for t in ("A", "B", "all")}
            ef = np.where(ens)[0]
'''+s[i1:]
open("build_patch.py","w").write(s); print("ok")
