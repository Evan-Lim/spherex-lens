s=open("build_patch.py").read()
s=s.replace("MIN_VISIT = 30 ","MIN_VISIT = 15 ")
old='''    sel = np.where((gm < 18.5) & inbox(gra, gde))[0] if len(G) else np.zeros(0, int)'''
new='''    box = inbox(gra, gde) if len(G) else np.zeros(0, bool)
    glim = 19.5
    if box.sum() > 6000:
        glim = min(19.5, float(np.sort(gm[box])[5999]))
    sel = np.where((gm < glim) & box)[0] if len(G) else np.zeros(0, int)'''
assert old in s; s=s.replace(old,new)
s=s.replace('''    return stars


# ---------------------------------------------------------------- main''','''    stars["glim"] = glim if len(G) else None
    return stars


# ---------------------------------------------------------------- main''')
old='''            model, zn = zp_model(lr, stars["bprp"], dx, dy, ens)
            if model is None:                      # relax once
                ens = (~stars["near_var"]) & (stars["gmag"] < 18.5) & (stars["dom"] >= 0.3) & (res["all"][1] >= 2) & (fA / eA > 10)
                model, zn = zp_model(lr, stars["bprp"], dx, dy, ens)
            P["ensemble"] = zn
            if model is None:
                P["dropped"] = "few ordinary"; log["pairs"].append(P); continue'''
new='''            model, zn = zp_model(lr, stars["bprp"], dx, dy, ens); P["zp_mode"] = "colour+plane"
            if model is None:                      # relax: fainter, less dominant, lower S/N
                ens = (~stars["near_var"]) & (stars["gmag"] < 19.5) & (stars["dom"] >= 0.3) & (res["all"][1] >= 2) & (fA / eA > 5)
                model, zn = zp_model(lr, stars["bprp"], dx, dy, ens); P["zp_mode"] = "relaxed"
            if model is None:                      # sparse field: constant zero point from >=5 stars, else 1.0
                m5 = ens & np.isfinite(lr)
                zc = float(np.median(lr[m5])) if m5.sum() >= 5 else 0.0
                model = (lambda b, x, y, zc=zc: np.full(len(x), zc)); zn = int(m5.sum())
                P["zp_mode"] = "median" if m5.sum() >= 5 else "unity (matched-wavelength zp = 1.00 +- 0.01 in v16)"
            P["ensemble"] = zn'''
assert old in s; s=s.replace(old,new)
old='''                if len(ok) >= 10:'''
new='''                if len(ok) < 10:                   # too few ordinary stars to measure scatter: conservative floor
                    s_all = np.where(np.isfinite(fc[t]), max(0.03, 1.4826 * float(np.median(np.abs(fc[t][ok] - np.median(fc[t][ok])))) if len(ok) >= 3 else 0.03), np.nan)
                if len(ok) >= 10:'''
assert old in s; s=s.replace(old,new)
s=s.replace('log["n_stars"], log["n_catvar"] = ns, int(stars["is_var"].sum())','log["n_stars"], log["n_catvar"], log["gaia_limit"] = ns, int(stars["is_var"].sum()), stars.get("glim")')
open("build_patch.py","w").write(s)
print("ok")
