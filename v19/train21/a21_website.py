"""A21: labelled real-sky detections through the WEBSITE path, with the red/blue detector stacks (audit P18).

= train20/a4_website_path.py, plus:
  * every visit pair is searched in the all-detector stack AND the blue (D1-D3) and red (D4-D6) stacks
    (repo spherexlens/eval/harness.stack_detections, the code the website runs); each row keeps "stack" and the
    S of all three stacks at the detection ("stack_s")
  * labels (one rule set everywhere, report audit21 section 4):
      - a Track-4 labelled detection of the same pair within 6"  -> its label (changed_real / steady / catalogued_quiet)
      - else a Track-4 ordinary-star row (no variable catalogue, matched star <= 3") with |change| < 10% and < 2 sigma,
        G < 19                                                     -> "steady_cat" (half weight in training)
      - else a catalogued variable of the Track-4 star table within 3" (same pair): changed_real if
        |change| >= 10% at >= 3 sigma, catalogued_quiet if |change| + 2 sigma < 10%, else grey  (this labels
        red/blue detections of real changes that Track 4's all-detector search never saw)
      - else "unlabelled"
  * new v19 fields (train21/cache, realexam21) as well as the 42 Track-4 patches
Output: train21/out/a21_<patch>.json.  Usage (repo venv):  python a21_website.py [patches...]
"""
import glob, json, os, re, sys, time, warnings
import numpy as np
warnings.filterwarnings("ignore")
sys.path.insert(0, r"C:/Users/User/spherex-lens")
os.environ.setdefault("SPHEREX_ML_FEATURE_CACHE", "0")
from astropy.io import fits
import config
from step2_coadd import make_target_wcs
from spherexlens.eval import harness
from spherexlens import stacks as STK
from spherexlens.ml import serve, v18, v19feat
sys.path.insert(0, r"C:/Users/User/spherex-ml/v19/train20")
import a4_website_path as A4

ROOT = r"C:/Users/User/spherex-ml"
HERE = os.path.dirname(os.path.abspath(__file__))
T4, T21 = os.path.join(ROOT, "v18", "track4"), HERE
OUT = os.path.join(HERE, "out"); os.makedirs(OUT, exist_ok=True)
MATCH, STAR_MATCH = 6.0, 3.0
bundle = serve.load_model(force=True)


def where(patch):
    """(label npz, star table npz, rows.json dir, catalogue json) for an old or a new patch."""
    new = os.path.exists(os.path.join(T21, "realexam21", f"{patch}.npz"))
    if new:
        return (os.path.join(T21, "realexam21", f"{patch}.npz"), os.path.join(T21, "startables21", f"{patch}.npz"),
                os.path.join(T21, "cache"), os.path.join(T21, "catalogs", f"{patch}.json"))
    return (os.path.join(T4, "realexam8", f"{patch}.npz"), os.path.join(T4, "startables", f"{patch}.npz"),
            os.path.join(T4, "cache"), os.path.join(ROOT, "v17", "track2", "catalogs", f"{patch}.json"))


def load_meta(patch, cache_dir):
    old = A4.T4
    try:
        A4.T4 = os.path.dirname(cache_dir) if cache_dir.endswith("cache") else old
        return A4.load_meta(patch)
    finally:
        A4.T4 = old


def label_tables(lab, stt, key):
    m = lab["pair"].astype(str) == key
    L = lab["label4"].astype(str)[m]
    prov = lab["provenance"].astype(str)[m]
    fa, sg = lab["fc_A"].astype(float)[m], lab["sig"].astype(float)[m]
    g, sep = lab["gmag"].astype(float)[m], lab["sep_arcsec"].astype(float)[m]
    sid = lab["star_id"].astype(int)[m]; nA = lab["n_A"].astype(float)[m]
    steady_cat = ((sid >= 0) & (prov == "") & np.isfinite(fa) & (nA >= 2) & (np.abs(fa) < 0.10) & (np.abs(sg) < 2)
                  & (g < 19) & (sep < STAR_MATCH) & (L != "steady"))
    L2 = np.where(np.isin(L, ["changed_real", "steady", "catalogued_quiet"]), L, np.where(steady_cat, "steady_cat", ""))
    rows = dict(ra=lab["ra"].astype(float)[m], dec=lab["dec"].astype(float)[m], label=L2, uid=lab["star_uid"].astype(str)[m],
                vclass=lab["vclass"].astype(str)[m], gmag=g, fc=fa)
    s = None
    if stt is not None:
        ms = stt["pair"].astype(str) == key
        fa_s, sg_s = stt["fc_A"].astype(float)[ms], stt["sig_A"].astype(float)[ms]
        err = np.abs(fa_s / np.where(sg_s != 0, sg_s, np.nan))
        ls = np.where(np.isfinite(fa_s) & (np.abs(fa_s) >= 0.10) & (np.abs(sg_s) >= 3), "changed_real",
                      np.where(np.isfinite(fa_s) & (np.abs(fa_s) + 2 * err < 0.10), "catalogued_quiet", ""))
        s = dict(ra=stt["ra"].astype(float)[ms], dec=stt["dec"].astype(float)[ms], label=ls, uid=stt["uid"].astype(str)[ms],
                 vclass=stt["vclass"].astype(str)[ms], gmag=stt["gmag"].astype(float)[ms], fc=fa_s)
    return rows, s


def nearest(T, ra, dec, r):
    if T is None or not len(T["ra"]):
        return -1, None
    sep = np.hypot((T["ra"] - ra) * np.cos(np.radians(dec)), T["dec"] - dec) * 3600
    j = int(np.argmin(sep))
    return (j, float(sep[j])) if sep[j] < r else (-1, None)


def run(patch):
    t0 = time.time()
    lab_f, stt_f, cache_dir, cat_f = where(patch)
    lab = np.load(lab_f, allow_pickle=True)
    stt = np.load(stt_f, allow_pickle=True) if os.path.exists(stt_f) else None
    pairs = sorted(k for k in set(lab["pair"].astype(str)) if re.fullmatch(r"\d+-\d+", k))
    J, ex = load_meta(patch, cache_dir)
    ra0, dec0 = J["ra"], J["dec"]
    for e in ex:
        try:
            e["lc"] = A4.lnlam(e, ra0, dec0)
        except Exception:
            e["lc"] = np.nan
    cat = json.load(open(cat_f))
    nvis = 1 + max(e["visit"] for e in ex)
    field = dict(target=patch, meta={"meta": {"ra": ra0, "dec": dec0}}, ra=ra0, dec=dec0, npix=int(config.NPIX),
                 pixscale=float(config.PIXSCALE_ARCSEC), wcs=make_target_wcs(ra0, dec0, npix=int(config.NPIX)),
                 catalogs=cat.get("repo") or {}, exposures=[],
                 epoch_mjd={v: float(np.mean([e["mjd"] for e in ex if e["visit"] == v])) for v in range(nvis)})
    rows, pinfo = [], []
    for key in pairs:
        va, vb = (int(x) for x in key.split("-"))
        groups, worst = A4.website_groups(ex, va, vb)
        if len(groups[va]) < 2 or len(groups[vb]) < 2:
            pinfo.append({"pair": key, "dropped": "few exposures"}); continue
        try:
            stacks, noise_maps, excluded, n_bands, extras = harness.coadd(field, groups)
            psf = harness.psf_from_extras(extras, [va, vb], [x["path"] for x in groups[va] + groups[vb]], field["pixscale"])
            s1, s2 = harness.scalar_noise(noise_maps[va]), harness.scalar_noise(noise_maps[vb])
            D, S = harness.subtract(stacks[va], stacks[vb], s1, s2, psf)
            dt = harness.dt_years(field, va, vb)
            dets = harness.detect(S, dt, None, field["pixscale"])
            for d in dets:
                d["epochs"] = (va, vb)
            extra, smaps = harness.stack_detections(field, groups, va, vb, dets, S_all=S, names=("blue", "red"))
            dets = STK.annotate(sorted(dets + extra, key=lambda d: -d["snr"]), {(va, vb): smaps})
        except Exception as exc:
            pinfo.append({"pair": key, "dropped": f"{type(exc).__name__}: {exc}"}); continue
        ctx = harness.make_ctx(field, stacks, noise_maps, excluded, n_bands, va, vb, D, S, dets, psf, extras=extras)
        ctx["dt_years"] = dt; ctx["raw_catalogs"] = field["catalogs"]
        pinfo.append({"pair": key, "n_a": len(groups[va]), "n_b": len(groups[vb]), "n_det": len(dets),
                      "n_by_stack": {n: sum(d.get("stack") == n for d in dets) for n in STK.NAMES},
                      "stacks_compared": sorted(smaps), "worst_dlnlam_centre": round(float(max(worst)), 4) if worst else None})
        if not dets:
            continue
        serve.score_detections(dets, ctx, bundle)
        F, on_star = v18.vectors(dets, ctx)
        X = v19feat.extra(dets, ctx, groups, va, vb)
        T, Ts = label_tables(lab, stt, key)
        for d, f, st, xe in zip(dets, F, on_star, X):
            p = harness.detection_position(d)
            if p is None:
                continue
            ra, dec = (float(v) for v in field["wcs"].pixel_to_world_values(p[1], p[0]))
            lbl, uid, how, vcl, gm, sep = "unlabelled", "", "", "", None, None
            j, s = nearest(T, ra, dec, MATCH)
            if j >= 0 and T["label"][j]:
                lbl, uid, how, vcl, gm, sep = T["label"][j], T["uid"][j], "track4_row", T["vclass"][j], T["gmag"][j], s
            else:
                j, s = nearest(Ts, ra, dec, STAR_MATCH)
                if j >= 0 and Ts["label"][j]:
                    lbl, uid, how, vcl, gm, sep = Ts["label"][j], Ts["uid"][j], "star_table", Ts["vclass"][j], Ts["gmag"][j], s
            rows.append({"patch": patch, "pair": key, "ra": ra, "dec": dec, "kind": d.get("kind"), "snr": d.get("snr"),
                         "stack": d.get("stack", "all"), "stack_s": d.get("stack_s") or {},
                         "p": (d.get("ml") or {}).get("real_bogus"), "on_star": bool(st),
                         "label": lbl, "how": how, "star_uid": uid, "vclass": vcl,
                         "gmag": None if gm is None or not np.isfinite(gm) else float(gm), "sep": sep,
                         "F": [None if not np.isfinite(x) else float(x) for x in f],
                         "X": [None if not np.isfinite(x) else float(x) for x in xe]})
    json.dump({"patch": patch, "pairs": pinfo, "rows": rows}, open(os.path.join(OUT, f"a21_{patch}.json"), "w"))
    n = {k: sum(r["label"] == k for r in rows) for k in ("changed_real", "steady", "steady_cat", "catalogued_quiet")}
    ns = {k: sum(r["stack"] == k for r in rows) for k in STK.NAMES}
    print(f"{patch:16s} pairs={len(pairs):3d} dets={len(rows):5d} {n} stacks={ns} [{time.time() - t0:.0f}s]", flush=True)


if __name__ == "__main__":
    patches = [a for a in sys.argv[1:] if not a.startswith("--")] or (sorted(os.path.basename(p)[:-4] for p in glob.glob(os.path.join(T4, "realexam8", "*.npz")))
                               + sorted(os.path.basename(p)[:-4] for p in glob.glob(os.path.join(T21, "realexam21", "*.npz"))))
    for p in patches:
        if os.path.exists(os.path.join(OUT, f"a21_{p}.json")) and "--force" not in sys.argv:
            continue
        try:
            run(p)
        except Exception as exc:
            import traceback; traceback.print_exc()
            print(p, "FAILED", type(exc).__name__, exc, flush=True)
    print("done")
