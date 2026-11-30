"""v19 candidate (train21): data-centric training on website-path rows, red/blue stacks, per-star weights.

Data (all through the website's own code path, red/blue stacks on, same-detector noise rule):
  real   out/a21_*.json   old Track-4 patches + new v19 fields (train21/fields21.json)
           changed_real -> 1;  steady / catalogued_quiet -> 0;  steady_cat -> 0 at half weight
  fake   out/c21_null_*.json   empty sky (two halves of one visit) on the 18 website fields -> 0, small share
  sim    v18's co-add simulations (v17a), small share (movers / glitches the real rows hardly contain)
Not used: A2 planted sources (positives only, no red/blue maps -> "stack features missing = real" shortcut),
          Track-4 all-exposure co-add rows (same stars as the website-path rows, other detection path).

Weights (report audit21 C1/M2/M3): every labelled STAR has total weight 1 in its class (0.5 for steady_cat),
split over its rows; fakes equal per field; then source shares SHARE; then classes balanced.
Inputs: v18's 61 + v19feat 11 + 6 stack features, minus DROP (sky position, crowding, star-type colour).
Recipe: v18's (experts all / move / var -> 5-seed judge), GroupKFold(6) by patch/field, all scores out-of-fold.
Report: per region, at the cut where the candidate has v18's fake rate, plus v18's own score on the same rows.
Usage (spherex-ml venv): python train21.py [--tag NAME] [--save] [--no-sim]
"""
import argparse, glob, json, os, sys
import numpy as np
from sklearn.model_selection import GroupKFold
from sklearn.metrics import roc_auc_score

HERE = os.path.dirname(os.path.abspath(__file__)); OUT = os.path.join(HERE, "out")
sys.path.insert(0, r"C:/Users/User/spherex-ml/v19/train20"); sys.path.insert(0, r"C:/Users/User/spherex-ml/v17")
import train_v19 as T                          # noqa: E402  fit_predict / lgbm / fit_full / tree export
V18_NAMES = ['snr', 'snr_minus', 'fwhm_ratio', 'ellipticity', 'psf_chi2', 'dipole_symmetry', 'dipole_sep_px', 'kind_dipole',
             'kind_monopole', 'kind_monopole_negative', 'bright_star_dist_arcsec', 'bright_star_gmag', 'masked_frac', 'noise_ratio',
             'exposure_quality', 'abs_ecl_lat_deg', 'der0', 'der1', 'der2', 'der3', 'der4', 'der5', 'der6', 'd_net_ratio',
             'd_core_ratio', 'd_ring_ratio', 'd_psf_corr', 'd_peak_offset', 'd_neg_frac', 'p2_0', 'p2_1', 'p2_2', 'p2_3', 'p2_4',
             'p2_5', 'p2_6', 'ctx0', 'ctx1', 'ctx2', 'ctx3', 'ctx4', 'ctx5', 'ctx6', 'ctx7', 'ctx8', 'ctx9', 'col0', 'col1', 'col2',
             'col3', 'col4', 'col5', 'col6', 'col7', 'col8', 'miss_fwhm', 'miss_psfchi2', 'miss_noise', 'miss_snrminus',
             'miss_colour', 'gmag_capped']
STACK_NAMES = ["s_all", "s_blue", "s_red", "from_blue", "from_red", "red_blue_contrast"]
NAMES = V18_NAMES + T.X_NAMES + STACK_NAMES
DROP = {"abs_ecl_lat_deg",          # sky position: LMC = high |ecliptic latitude| (AUC 0.88 alone)
        "ctx2",                     # crowding: AUC 0.85 overall, 0.50 inside a region
        "e1_w1w2", "e1_bprp"}       # star colour: picks red giants, not change (0.92 alone), missing mostly for fakes
DROP |= set(n for n in os.environ.get("T21_EXTRA_DROP", "").split(",") if n)   # experiments: e.g. T21_EXTRA_DROP=col0,col1
USED = [i for i, n in enumerate(NAMES) if n not in DROP]
SHARE = {"real": 1.0, "fake": float(os.environ.get("SHARE_FAKE", 0.25)), "sim": float(os.environ.get("SHARE_SIM", 0.5))}
WEB = {"CANDIDATE", "POSSIBLE_UNKNOWN_ASTEROID", "KNOWN_STATIC_CHANGED"}
NEW = {f["name"]: f["kind"] for f in json.load(open(os.path.join(HERE, "fields21.json")))}
BULGE = {"Baades_Window", "Bulge_East", "Bulge_North", "Bulge_Plaut", "Bulge_South", "Bulge_West", "SgrA_star", "Ophiuchus_Plane",
         "M22", "M4", "M55", "Lagoon_M8"}


def region(p):
    if p in NEW:
        return "new_" + NEW[p]
    if p.startswith("LMC"):
        return "LMC"
    if p.startswith("SMC"):
        return "SMC"
    return "bulge" if p in BULGE else "other_old"


def stack_feats(r):
    s = r.get("stack_s") or {}
    a, b, rd = (float(s[k]) if k in s and s[k] is not None else np.nan for k in ("all", "blue", "red"))
    st = r.get("stack", "all")
    c = (rd - b) / (abs(rd) + abs(b)) if np.isfinite(rd) and np.isfinite(b) and (abs(rd) + abs(b)) > 0 else np.nan
    return [a, b, rd, float(st == "blue"), float(st == "red"), c]


def vec(r):
    return [np.nan if v is None else v for v in r["F"]] + [np.nan if v is None else v for v in r["X"]] + stack_feats(r)


def load_web():
    R, nreal = [], {}
    for f in sorted(glob.glob(os.path.join(OUT, "a21_*.json"))):
        d = json.load(open(f))
        for r in d["rows"]:
            if r["label"] not in ("changed_real", "steady", "steady_cat", "catalogued_quiet"):
                continue
            R.append(dict(src="real", y=int(r["label"] == "changed_real"), group=d["patch"], region=region(d["patch"]),
                          label=r["label"], star=r["star_uid"] or f"{d['patch']}:{r['ra']:.5f}", kind=r["kind"] or "",
                          stack=r.get("stack", "all"), vclass=r.get("vclass") or "", gmag=r.get("gmag"),
                          p18=r["p"], x=vec(r), cat=None, area=None))
    for f in sorted(glob.glob(os.path.join(OUT, "c21_null_*.json"))):
        d = json.load(open(f)); nreal[d["field"]] = len(d["realisations"])
        for r in d["rows"]:
            R.append(dict(src="fake", y=0, group=d["field"], region="fake_" + d["field"], label="fake", star="",
                          kind=r["kind"] or "", stack=r.get("stack", "all"), vclass="", gmag=None, p18=r["p"], x=vec(r),
                          cat=r["cat"], area=r["area_scale"]))
    return R, nreal


def load_sim():
    import train_v19b as B
    O = B.old_rows()
    m = O["src"] == "sim"
    X = np.column_stack([O["F"][m], np.full((m.sum(), len(T.X_NAMES) + len(STACK_NAMES)), np.nan, np.float32)])
    return [dict(src="sim", y=int(yy), group=str(gg), region="sim", label="sim", star="", kind=str(kk), stack="all",
                 vclass="", gmag=None, p18=None, x=None, cat=None, area=None, w0=float(ww))
            for yy, gg, kk, ww in zip(O["y"][m], O["group"][m], O["kind"][m], O["w"][m])], X


def weights(R):
    n = len(R); w = np.zeros(n, np.float64)
    src = np.array([r["src"] for r in R]); y = np.array([r["y"] for r in R])
    # real: each star weight 1 in its class (steady_cat 0.5), split over its rows
    real = np.where(src == "real")[0]
    by = {}
    for i in real:
        by.setdefault((R[i]["star"], R[i]["y"]), []).append(i)
    for (_, _), idx in by.items():
        tot = 0.5 if all(R[i]["label"] == "steady_cat" for i in idx) else 1.0
        for i in idx:
            w[i] = tot / len(idx)
    # fakes: equal per field
    fk = np.where(src == "fake")[0]
    g = np.array([r["group"] for r in R])
    for gg in np.unique(g[fk]):
        k = fk[g[fk] == gg]; w[k] = 1.0 / len(k)
    # sims: v18's own weights, equal per sim field
    sm = np.where(src == "sim")[0]
    for gg in np.unique(g[sm]):
        k = sm[g[sm] == gg]; ww = np.array([R[i]["w0"] for i in k]); w[k] = ww / max(ww.sum(), 1e-12)
    # source shares relative to the real-row total, then balance classes
    real_tot = w[src == "real"].sum()
    for s, share in SHARE.items():
        m = src == s
        if m.any() and s != "real":
            w[m] *= share * real_tot / w[m].sum()
    w[y == 0] *= w[y == 1].sum() / w[y == 0].sum()
    return (w / w.mean()).astype(np.float32)


def fakes_per_field(R, q, cut, nreal):
    src = np.array([r["src"] for r in R]); cat = np.array([r["cat"] for r in R]); area = np.array([r["area"] or 0 for r in R], float)
    m = (src == "fake") & np.isin(cat, list(WEB)) & (q >= cut)
    return float(area[m].sum() / max(sum(nreal.values()), 1))


def cut_for(R, q, target, nreal):
    """Lowest cut whose fakes per field <= target."""
    for c in np.round(np.arange(0.05, 0.99, 0.005), 3):
        if fakes_per_field(R, q, c, nreal) <= target + 1e-9:
            return float(c)
    return 0.99


def star_table(R, q, cut, mask):
    stars = {}
    for i in np.where(mask)[0]:
        stars.setdefault(R[i]["star"], []).append(q[i] >= cut)
    return sum(any(v) for v in stars.values()), len(stars)


def report(R, nreal, p, tag):
    src = np.array([r["src"] for r in R]); y = np.array([r["y"] for r in R]); reg = np.array([r["region"] for r in R])
    lab = np.array([r["label"] for r in R]); stk = np.array([r["stack"] for r in R])
    p18 = np.array([np.nan if r["p18"] is None else r["p18"] for r in R], float)
    out = {"tag": tag, "share": SHARE, "dropped_features": sorted(DROP)}
    c18 = 0.5
    f18 = fakes_per_field(R, p18, c18, nreal)
    c19 = cut_for(R, p, f18, nreal)
    out["equal_fake_rate"] = {"v18_cut": c18, "v18_fakes_per_field": round(f18, 3), "cand_cut": c19,
                              "cand_fakes_per_field": round(fakes_per_field(R, p, c19, nreal), 3),
                              "cand_fakes_per_field@0.5": round(fakes_per_field(R, p, 0.5, nreal), 3),
                              "no_model_fakes_per_field": round(fakes_per_field(R, np.ones(len(R)), 0.0, nreal), 3)}
    regions = ["LMC", "SMC", "bulge", "other_old", "new_lpv", "new_yso", "new_blazar", "new_nep", "new_gc"]
    tab = {}
    for rg in regions + ["ALL_NOT_LMC", "ALL_NEW", "ALL"]:
        m = src == "real"
        if rg == "ALL_NOT_LMC":
            m = m & (reg != "LMC")
        elif rg == "ALL_NEW":
            m = m & np.char.startswith(reg.astype(str), "new_")
        elif rg != "ALL":
            m = m & (reg == rg)
        pos, neg = m & (y == 1), m & (y == 0)
        row = {}
        for name, q, c in (("v18", p18, c18), ("cand", p, c19)):
            k, n = star_table(R, q, c, pos)
            ks, ns = star_table(R, q, c, neg)
            row[name] = {"changed_stars_kept": f"{k}/{n}", "not_changed_stars_flagged": f"{ks}/{ns}"}
            if pos.any() and neg.any():
                try:
                    row[name]["auc"] = round(float(roc_auc_score(y[m], np.nan_to_num(q[m]))), 3)
                except ValueError:
                    pass
        row["rows"] = {"changed": int(pos.sum()), "not_changed": int(neg.sum())}
        tab[rg] = row
    out["by_region"] = tab
    # red/blue-only real changes (found only by the extra stacks)
    for s in ("blue", "red"):
        m = (src == "real") & (y == 1) & (stk == s)
        out[f"changed_found_only_in_{s}"] = {n: "%d/%d" % star_table(R, q, c, m) for n, q, c in (("v18", p18, c18), ("cand", p, c19))}
    # shortcut check: does the candidate's score separate LMC from elsewhere among NOT-changed stars?
    neg = (src == "real") & (y == 0)
    try:
        out["shortcut_lmc_vs_rest_among_not_changed_auc"] = {
            n: round(float(roc_auc_score((reg[neg] == "LMC").astype(int), np.nan_to_num(q[neg]))), 3) for n, q in (("v18", p18), ("cand", p))}
    except ValueError:
        pass
    return out


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--tag", default="cand21"); ap.add_argument("--save", action="store_true")
    ap.add_argument("--no-sim", action="store_true"); a = ap.parse_args()
    R, nreal = load_web()
    Xw = np.array([r["x"] for r in R], np.float32)
    if not a.no_sim:
        S, Xs = load_sim(); R = R + S; Xall = np.vstack([Xw, Xs]).astype(np.float32)
    else:
        Xall = Xw
    Xall = Xall[:, USED]
    y = np.array([r["y"] for r in R]); g = np.array([r["group"] for r in R]); k = np.array([r["kind"] for r in R])
    w = weights(R)
    src = np.array([r["src"] for r in R])
    print({s: int((src == s).sum()) for s in SHARE}, "groups", len(np.unique(g)),
          "changed stars", len({r["star"] for r in R if r["src"] == "real" and r["y"] == 1}),
          "not-changed stars", len({r["star"] for r in R if r["src"] == "real" and r["y"] == 0}), flush=True)
    p = np.full(len(y), np.nan)
    # never-trained rows scored out of fold with their field's fold (out/extra_uncat.json: uncatalogued changes)
    E = json.load(open(os.path.join(OUT, "extra_uncat.json"))) if os.path.exists(os.path.join(OUT, "extra_uncat.json")) else []
    Xe = np.array([vec(r) for r in E], np.float32)[:, USED] if E else None
    ge = np.array([r["patch"] for r in E]); ke = np.array([r["kind"] or "" for r in E]); pe = np.full(len(E), np.nan)
    for i, (tr, te) in enumerate(GroupKFold(6).split(Xall, y, g)):
        se = np.where(np.isin(ge, np.unique(g[te])))[0] if E else np.array([], int)
        Xt = np.vstack([Xall[te], Xe[se]]) if len(se) else Xall[te]
        kt = np.concatenate([k[te], ke[se]]) if len(se) else k[te]
        q = T.fit_predict(Xall[tr], y[tr], w[tr], k[tr], g[tr], Xt, kt)
        p[te] = q[:len(te)]
        if len(se):
            pe[se] = q[len(te):]
        print("fold", i, "done", flush=True)
    if E:
        os.makedirs(os.path.join(HERE, "results"), exist_ok=True)
        np.save(os.path.join(HERE, "results", f"{a.tag}_extra.npy"), pe)
    nw = int((src != "sim").sum())
    res = report(R[:nw], nreal, p[:nw], a.tag)
    e = T.lgbm(0).fit(Xall, y, sample_weight=w)
    gain = e.booster_.feature_importance("gain"); names = [NAMES[i] for i in USED]
    order = np.argsort(-gain)[:15]
    res["top_gain"] = [(names[i], round(float(gain[i] / gain.sum()), 3)) for i in order]
    res["stack_feature_gain_share"] = round(float(sum(gain[j] for j, n in enumerate(names) if n in STACK_NAMES) / gain.sum()), 3)
    os.makedirs(os.path.join(HERE, "results"), exist_ok=True)
    json.dump(res, open(os.path.join(HERE, "results", f"{a.tag}.json"), "w"), indent=1)
    np.save(os.path.join(HERE, "results", f"{a.tag}_oof.npy"), p)
    print(json.dumps(res, indent=1))
    if a.save:
        experts, judges, _ = T.fit_full(Xall, y, w, k, g)
        import joblib
        joblib.dump(dict(experts=experts, judges=judges, names=names, used=USED, all_names=NAMES, res=res),
                    os.path.join(HERE, "results", f"{a.tag}_model.joblib"))


if __name__ == "__main__":
    main()
