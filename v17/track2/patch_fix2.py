s=open("build_patch.py").read()
# per-detection pooled significance
old='''                            sig=fc["A"][s] / sc["A"][s], sig_B=fc["B"][s] / sc["B"][s], n_A=res["A"][1][s], n_B=res["B"][1][s],'''
new='''                            sig=fc["A"][s] / sc["A"][s], sig_B=fc["B"][s] / sc["B"][s], sig_all=fc["all"][s] / sc["all"][s],
                            n_A=res["A"][1][s], n_B=res["B"][1][s],'''
assert old in s; s=s.replace(old,new)
old='''                vals = dict(extra=np.nan, fc_A=np.nan, fc_B=np.nan, fc_all=np.nan, sig=np.nan, sig_B=np.nan, n_A=0, n_B=0, chi2_const=np.nan,'''
new='''                vals = dict(extra=np.nan, fc_A=np.nan, fc_B=np.nan, fc_all=np.nan, sig=np.nan, sig_B=np.nan, sig_all=np.nan, n_A=0, n_B=0, chi2_const=np.nan,'''
assert old in s; s=s.replace(old,new)
s=s.replace('''"provenance", "fc_A", "fc_B", "fc_all", "sig", "sig_B",''','''"provenance", "fc_A", "fc_B", "fc_all", "sig", "sig_B", "sig_all",''')
# per-star table of catalogued variables, all pairs
old='''    log["funnel"] = fun'''
new='''    log["funnel"] = fun
    det_stars = {}
    for i in range(len(out["star_id"])):
        det_stars.setdefault(out["pair"][i], set()).add(int(out["star_id"][i]))
    cv = np.where(stars["is_var"])[0]
    T = []
    for (va, vb), (fc, sc, res) in meas.items():
        pr = f"{va}-{vb}"
        for s in cv:
            T.append((pr, s, stars["ra"][s], stars["dec"][s], stars["gmag"][s], stars["dom"][s], ",".join(sorted(stars["prov"][s])),
                      stars["vtype"][s], stars["vamp"][s], fc["A"][s], fc["A"][s] / sc["A"][s], fc["all"][s], fc["all"][s] / sc["all"][s],
                      res["A"][1][s], int(pr in pair_fc and s in det_stars.get(pr, ()))))
    os.makedirs(os.path.join(HERE, "startables"), exist_ok=True)
    cols = ("pair", "star", "ra", "dec", "gmag", "dom", "prov", "vtype", "vamp", "fc_A", "sig_A", "fc_all", "sig_all", "n_A", "detected")
    np.savez_compressed(os.path.join(HERE, "startables", f"{patch}.npz"), **{c: np.array([t[k] for t in T], dtype=(str if c in ("pair", "prov", "vtype") else float)) for k, c in enumerate(cols)} if T else {})'''
assert old in s; s=s.replace(old,new)
open("build_patch.py","w").write(s); print("ok")
