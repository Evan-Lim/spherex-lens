"""Track 4 summary: label/vclass counts, visits before/after, funnel (catalogued star x run), parity vs realexam7.
usage: summarize4.py [variant_suffix]   (e.g. '' or '_sig5')  -> funnel{v}.csv, visits_before_after.csv, summary{v}.json + stdout"""
import collections, csv, glob, json, os, sys
import numpy as np

SCR = os.path.dirname(os.path.abspath(__file__)); T4 = os.path.dirname(SCR); ROOT = r"C:/Users/User/spherex-ml"   # spherex-ml root (track4 now lives in v18/)
T2 = os.path.join(ROOT, "v17", "track2")
V = sys.argv[1] if len(sys.argv) > 1 else ""
EX = os.path.join(T4, "realexam8" + V); ST = os.path.join(T4, "startables" + V); LG = os.path.join(T4, "logs", "build" + V)
CL = ("changed_real", "steady", "catalogued_quiet", "grey_zone", "none")
VCL = ("LPV", "pulsator", "eclipsing", "eruptive", "other", "none")
FN = ("snr", "snr_minus", "fwhm_ratio", "ellipticity", "psf_chi2", "dipole_symmetry", "dipole_sep_px", "kind_dipole", "kind_monopole",
      "kind_monopole_negative", "bright_star_dist_arcsec", "bright_star_gmag", "masked_frac", "noise_ratio", "exposure_quality",
      "n_pairs_seen", "colour_cross_detector", "spec_ch4", "spec_h2o", "spec_nir_slope", "abs_ecl_lat_deg", "asteroid_match")
CFN = ("ens_n", "ens_alpha_med", "ens_alpha_sd", "alpha_z", "ens_shift", "shift_proj", "shift_cos", "ens_r2flux_med", "r2flux_rel", "ens_alpha_absq90")
COLN = ("bprp", "g_w1", "star_sep", "dominance", "col_slope", "col_expected", "frac_raw", "frac_colcorr", "z_col")
S = {}

# ---------------- labels
tot = collections.Counter(); per = {}; vc = collections.Counter(); vc_ph = collections.Counter(); uniq = collections.defaultdict(set)
mode_ct = collections.Counter(); det_ct = collections.Counter(); coll_ct = collections.Counter()
for f in sorted(glob.glob(os.path.join(EX, "*.npz"))):
    p = os.path.basename(f)[:-4]; z = np.load(f)
    c = collections.Counter(z["label4"].tolist()); tot.update(c)
    pos = z["label4"] == "changed_real"
    for v, ph in zip(z["vclass"][pos], z["ptarget"][pos]):
        vc[v] += 1
        if ph:
            vc_ph[v] += 1
    for u in z["star_uid"][pos]:
        uniq[p].add(u)
    mode_ct.update(z["mode"].tolist()); det_ct.update(z["detector"].tolist())
    for cb in z["coll_B"][pos]:
        coll_ct[cb] += 1
    per[p] = dict(rows=len(z["y"]), **{k: c[k] for k in CL}, uniq_pos=len(uniq[p]), phase_pos=int((pos & (z["ptarget"] == 1)).sum()))
S["totals"] = {k: tot[k] for k in CL}; S["changed_by_vclass"] = {k: vc[k] for k in VCL}
S["changed_by_vclass_phase_targeted"] = {k: vc_ph[k] for k in VCL}
S["changed_unique_stars"] = sum(len(s) for s in uniq.values())
S["patches_with_changed"] = sum(1 for p in per if per[p]["changed_real"] > 0)
S["patches_ge5_changed"] = sorted([(p, per[p]["changed_real"], per[p]["uniq_pos"]) for p in per if per[p]["changed_real"] >= 5], key=lambda x: -x[1])
S["mode"] = dict(mode_ct); S["detector"] = dict(det_ct); S["changed_by_collections"] = dict(coll_ct)
S["per_patch"] = per

# ---------------- visits before/after
vb = []
for p in sorted(per) if per else []:
    L = json.load(open(os.path.join(LG, f"{p}.json")))
    L2 = json.load(open(os.path.join(T2, "logs", f"{p}.json"))) if os.path.exists(os.path.join(T2, "logs", f"{p}.json")) else {}
    used2 = sum(1 for P in L2.get("pairs", []) if "dropped" not in P)
    used4 = sum(1 for P in L["pairs"] if "dropped" not in P)
    ph4 = sum(1 for P in L.get("phase_pairs", []) if "dropped" not in P)
    vb.append(dict(patch=p, exposures_before=L2.get("n_exposures"), visits_before=L2.get("n_visits"),
                   visits_before_ge15=sum(1 for v in range(L2.get("n_visits") or 0) if True) if False else None,
                   pairs_used_before=used2, exposures_after=L["n_exposures"], new_qr3_exposures=L.get("n_new_exposures"),
                   visits_after=L["n_visits"], visits_after_ge15=sum(1 for v in L["visits"] if v["n"] >= 15),
                   gap_visits_after=1 + max(v["gvisit"] for v in L["visits"]),
                   visit_sizes_after="/".join(str(v["n"]) for v in L["visits"]),
                   visit_mjd_after="/".join(f"{v['mjd0']:.0f}" for v in L["visits"]),
                   pairs_used_after=used4, phase_pairs_used=ph4, changed_before=None, changed_after=per[p]["changed_real"]))
# fill before-side numbers from realexam7 / track2 visit sizes
sia = {r["patch"]: r for r in csv.DictReader(open(os.path.join(T4, "visits_before_after_sia.csv")))}
for r in vb:
    s = sia.get(r["patch"], {})
    r["visits_before_ge15"] = s.get("visits_before_ge15"); r["visit_sizes_before"] = s.get("visit_sizes_before")
    f7 = os.path.join(T2, "realexam7", f"{r['patch']}.npz")
    r["changed_before"] = int((np.load(f7)["label4"] == "changed_real").sum()) if os.path.exists(f7) else 0
if vb and not V:
    with open(os.path.join(T4, "visits_before_after.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(vb[0])); w.writeheader(); w.writerows(vb)
S["visits_before_after_totals"] = dict(pairs_before=sum(r["pairs_used_before"] for r in vb), pairs_after=sum(r["pairs_used_after"] for r in vb),
                                       phase_pairs=sum(r["phase_pairs_used"] for r in vb),
                                       visits_before=sum(r["visits_before"] or 0 for r in vb), visits_after=sum(r["visits_after"] for r in vb))

# ---------------- funnel from star tables
rows = []
for f in sorted(glob.glob(os.path.join(ST, "*.npz"))):
    z = np.load(f)
    if not z.files:
        continue
    n = len(z["pair"])
    rows.append({k: z[k] for k in z.files} | {"patch": np.array([os.path.basename(f)[:-4]] * n)})
FUN = []
if rows:
    A = {k: np.concatenate([r[k] for r in rows]) for k in rows[0]}
    meas = np.isfinite(A["fc_A"]) & (A["n_A"] >= 2)
    chg = meas & (np.abs(A["fc_A"]) >= 0.10) & (np.abs(A["sig_A"]) >= 3)
    det = A["detected"] == 1; ran = A["ran_detection"] == 1
    Sv = A["S_at_star"]; nd = A["nearest_det_arcsec"]
    sig = float(json.load(open(glob.glob(os.path.join(LG, "*.json"))[0])).get("sigma", 6.0))
    def stage(name, m):
        cu = chg & m
        cd = cu & det
        und = cu & ~det
        return dict(group=name, rows=int(m.sum()), measurable=int((meas & m).sum()), changed=int(cu.sum()), detected_rows=int((det & m).sum()),
                    changed_detected=int(cd.sum()), detection_rate=round(cd.sum() / max(cu.sum(), 1), 3),
                    undet_no_detection_run=int((und & ~ran).sum()),
                    undet_S_below_thr=int((und & ran & (Sv < sig)).sum()),
                    changed_sign_agree_S=int((cu & ran & (np.abs(Sv) >= sig) & (A["S_sign"] == np.sign(A["fc_A"]))).sum()),
                    undet_S_nan_masked_or_edge=int((und & ran & ~np.isfinite(Sv)).sum()),
                    undet_S_above_thr_det_within6=int((und & ran & (Sv >= sig) & (nd <= 6)).sum()),
                    undet_S_above_thr_no_det_within6=int((und & ran & (Sv >= sig) & ~(nd <= 6)).sum()),
                    undet_det_within6_any=int((und & ran & (nd <= 6)).sum()),
                    undet_det_within6to9=int((und & ran & (nd > 6) & (nd <= 9)).sum()),
                    undet_S_above_thr_sign_disagree=int((und & ran & (np.abs(Sv) >= sig) & (A["S_sign"] != np.sign(A["fc_A"]))).sum()),
                    undet_absS_ge5_lt_thr=int((und & ran & (np.abs(Sv) >= 5) & (np.abs(Sv) < sig)).sum()),
                    undet_absS_ge4_lt_thr=int((und & ran & (np.abs(Sv) >= 4) & (np.abs(Sv) < sig)).sum()),
                    median_absfc_changed=float(np.nanmedian(np.abs(A["fc_A"][cu]))) if cu.any() else None,
                    median_S_changed_undet=float(np.nanmedian(Sv[und & ran])) if (und & ran).any() else None,
                    median_S_changed_det=float(np.nanmedian(Sv[cd])) if cd.any() else None)
    reg = A["ptarget"] == 0
    FUN.append(stage("all (regular visit pairs)", reg))
    FUN.append(stage("phase-targeted runs", ~reg))
    for v in VCL[:-1]:
        FUN.append(stage(f"vclass={v} (regular)", reg & (A["vclass"] == v)))
        FUN.append(stage(f"vclass={v} (phase)", ~reg & (A["vclass"] == v)))
    g = A["gmag"]
    for lo, hi in ((0, 13), (13, 15), (15, 17), (17, 19), (19, 30)):
        FUN.append(stage(f"G {lo}-{hi} (regular)", reg & (g >= lo) & (g < hi)))
    FUN.append(stage("no Gaia (regular)", reg & ~np.isfinite(g)))
    dom = A["dom"]
    FUN.append(stage("dominance>=0.5 (regular)", reg & (dom >= 0.5)))
    FUN.append(stage("dominance<0.5 (regular)", reg & (dom < 0.5)))
    FUN.append(stage("|fc_A|>=0.3 (regular)", reg & (np.abs(A["fc_A"]) >= 0.3)))
    FUN.append(stage("brightened (regular)", reg & (A["fc_A"] > 0)))
    FUN.append(stage("faded (regular)", reg & (A["fc_A"] < 0)))
    with open(os.path.join(T4, f"funnel{V}.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(FUN[0])); w.writeheader(); w.writerows(FUN)
    S["funnel_all"] = FUN[0]; S["funnel_phase"] = FUN[1]
    S["unique_catvar_rows"] = dict(rows=int(reg.sum()), unique_stars=len(set(zip(A["patch"][reg], A["uid"][reg]))))

# ---------------- parity vs realexam7
par = {}
for name in ("M4", "Bulge_East", "Kepler_Field"):
    fa, fb = os.path.join(EX, f"{name}.npz"), os.path.join(T2, "realexam7", f"{name}.npz")
    if not (os.path.exists(fa) and os.path.exists(fb)):
        continue
    a, b = np.load(fa), np.load(fb)
    ra = a["ptarget"] == 0
    tab = {}
    for blk, names in (("X", FN), ("CF", CFN), ("COL", COLN)):
        for j, nm in enumerate(names):
            va, vb_ = a[blk][ra, j], b[blk][:, j]
            xa, xb = va[np.isfinite(va)], vb_[np.isfinite(vb_)]
            if len(xa) == 0 and len(xb) == 0:
                continue
            tab[f"{blk}.{nm}"] = (round(float(np.median(xa)), 4) if len(xa) else None, round(float(np.median(xb)), 4) if len(xb) else None)
    tab["kind_dipole_share"] = (round(float(np.mean(a["kind"][ra] == 0)), 3), round(float(np.mean(b["kind"] == 0)), 3))
    par[name] = dict(n_new=int(ra.sum()), n_old=len(b["y"]), medians=tab)
S["parity"] = par
json.dump(S, open(os.path.join(T4, f"summary{V}.json"), "w"), indent=1, default=str)
print(json.dumps({k: S[k] for k in S if k not in ("per_patch", "parity")}, indent=1, default=str))
for r in FUN:
    print(r)
