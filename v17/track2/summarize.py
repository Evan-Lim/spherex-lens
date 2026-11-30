"""Counts per class / patch, funnel totals, parity vs realexam6p_m -> printed markdown fragments."""
import glob, json, os, sys, collections
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
OLD = os.path.join(r"C:/Users/User/spherex-ml", "v16", "sandbox_v16", "mlsandbox", "realexam6p_m")
FN = ("snr", "snr_minus", "fwhm_ratio", "ellipticity", "psf_chi2", "dipole_symmetry", "dipole_sep_px", "kind_dipole", "kind_monopole",
      "kind_monopole_negative", "bright_star_dist_arcsec", "bright_star_gmag", "masked_frac", "noise_ratio", "exposure_quality",
      "n_pairs_seen", "colour_cross_detector", "spec_ch4", "spec_h2o", "spec_nir_slope", "abs_ecl_lat_deg", "asteroid_match")
CFN = ("ens_n", "ens_alpha_med", "ens_alpha_sd", "alpha_z", "ens_shift", "shift_proj", "shift_cos", "ens_r2flux_med", "r2flux_rel", "ens_alpha_absq90")
COLN = ("bprp", "g_w1", "star_sep", "dominance", "col_slope", "col_expected", "frac_raw", "frac_colcorr", "z_col")
CL = ("changed_real", "steady", "catalogued_quiet", "grey_zone", "none")

rows, fun, pairs = [], collections.Counter(), collections.Counter()
tot = collections.Counter(); per = {}
uniq_pos = collections.defaultdict(set)
for p in sorted(glob.glob(os.path.join(HERE, "logs", "*.json"))):
    L = json.load(open(p)); name = L["patch"]
    fun.update(L.get("funnel") or {})
    for P in L.get("pairs", []):
        pairs["dropped: " + P["dropped"].split(" (")[0] if "dropped" in P else "used"] += 1
    f = os.path.join(HERE, "realexam7", f"{name}.npz")
    c = collections.Counter()
    if os.path.exists(f):
        z = np.load(f)
        c.update(z["label4"].tolist())
        for lab, sid in zip(z["label4"], z["star_id"]):
            if lab == "changed_real":
                uniq_pos[name].add(int(sid))
    per[name] = (L.get("n_visits"), L.get("n_exposures"), c, len(uniq_pos[name]))
    tot.update(c)

print("## Per patch\n\n| patch | visits | exposures | detections | changed_real (unique stars) | steady | catalogued_quiet | grey_zone | none |\n|---|---|---|---|---|---|---|---|---|")
for n, (v, e, c, u) in per.items():
    print(f"| {n} | {v} | {e} | {sum(c.values())} | {c['changed_real']} ({u}) | {c['steady']} | {c['catalogued_quiet']} | {c['grey_zone']} | {c['none']} |")
print(f"\n**Totals**: " + ", ".join(f"{k} {tot[k]}" for k in CL) + f"; unique changed_real stars {sum(len(s) for s in uniq_pos.values())}")
print(f"Patches with >=5 changed_real detections: {sum(1 for n in per if per[n][2]['changed_real'] >= 5)}; with >=5 unique stars: {sum(1 for n in per if per[n][3] >= 5)}")
print("\n## Funnel (detection level)\n" + json.dumps(dict(fun), indent=0))
print("\n## Visit pairs\n" + json.dumps(dict(pairs), indent=0))

# parity on patches present in both
print("\n## Parity vs realexam6p_m (median of finite values; all detections)\n")
for name in [a for a in ("M4", "Bulge_East", "Kepler_Field", "SMC_Bar", "M22") if os.path.exists(os.path.join(HERE, "realexam7", f"{a}.npz"))][:3]:
    a, b = np.load(os.path.join(HERE, "realexam7", f"{name}.npz")), np.load(os.path.join(OLD, f"{name}.npz"))
    print(f"### {name}: new n={len(a['y'])}, v16 n={len(b['y'])}\n\n| feature | realexam7 | realexam6p |\n|---|---|---|")
    for blk, names in (("X", FN), ("CF", CFN), ("COL", COLN)):
        for j, nm in enumerate(names):
            va, vb = a[blk][:, j], b[blk][:, j]
            fa, fb = va[np.isfinite(va)], vb[np.isfinite(vb)]
            if len(fa) == 0 and len(fb) == 0:
                continue
            print(f"| {blk}.{nm} | {np.median(fa) if len(fa) else float('nan'):.3g} | {np.median(fb) if len(fb) else float('nan'):.3g} |")
    print(f"| kind dipole share | {np.mean(a['kind'] == 0):.2f} | {np.mean(b['kind'] == 0):.2f} |\n")
