s=open("build_patch.py").read()
old='''def noise_model(fc, rerr, fA, ordinary):'''
new='''def noise_model(fc, rerr, fA, ordinary, dom=None):
    """Crowding-aware wrapper: isolated (dominance >= 0.5) and blended stars get separate noise curves."""
    if dom is None:
        return _noise_model(fc, rerr, fA, ordinary)
    iso = np.nan_to_num(dom, nan=0.0) >= 0.5
    out = np.full(len(fc), np.nan)
    for grp in (iso, ~iso):
        o = _noise_model(fc, rerr, fA, ordinary & grp)
        out[grp] = o[grp]
    return out


def _noise_model(fc, rerr, fA, ordinary):'''
assert old in s; s=s.replace(old,new)
old='''            sc = {t: noise_model(fc[t], res[t][2], fA, ordinary) for t in ("A", "B", "all")}'''
new='''            sc = {t: noise_model(fc[t], res[t][2], fA, ordinary, stars["dom"]) for t in ("A", "B", "all")}'''
assert old in s; s=s.replace(old,new); open("build_patch.py","w").write(s)
p="fp_check.py"; t=open(p).read(); t=t.replace('sc = B.noise_model(fc, res["A"][2], fA, ordinary)','sc = B.noise_model(fc, res["A"][2], fA, ordinary, st["dom"])')
t=t.replace('for nm, m in (("ordinary", ordn), ("catvar", st["is_var"])):','for nm, m in (("ordinary", ordn), ("ord_iso", ordn & (np.nan_to_num(st["dom"]) >= 0.5)), ("catvar", st["is_var"]), ("catvar_iso", st["is_var"] & (np.nan_to_num(st["dom"]) >= 0.5))):')
open(p,"w").write(t); print("ok")
