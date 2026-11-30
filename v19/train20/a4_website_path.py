"""A4: labelled real changes through the WEBSITE path.

For every Track-4 patch and every visit pair that holds labelled stars (realexam8: changed_real / steady /
catalogued_quiet), choose exposures the way the website's download does (step1: per detector and visit,
the 2 exposures closest to one common wavelength at the field centre, no hard limit), co-add all detectors
per visit, subtract, detect at 6 sigma, compute the v18 features with the website's code and score with
the served v18 bundle.  Detections are labelled by position (6") against the labelled stars of that pair.

Output: train20/out/a4_<patch>.json.  Usage (repo venv):  python a4_website_path.py [patches...]
"""
import glob, json, os, re, sys, time, warnings
import numpy as np
warnings.filterwarnings("ignore")
sys.path.insert(0, r"C:/Users/User/spherex-lens")
os.environ.setdefault("SPHEREX_ML_FEATURE_CACHE", "0")
from astropy.io import fits
from astropy.wcs import WCS
import config
from step2_coadd import make_target_wcs
from spherexlens.eval import harness
from spherexlens.ingest import lvf
from spherexlens.ml import serve, v18
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import v19feat

ROOT = r"C:/Users/User/spherex-ml"
T4 = os.path.join(ROOT, "v18", "track4"); FULL = os.path.join(ROOT, "v16", "sandbox_v16", "mlsandbox", "fullcache")
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "out"); os.makedirs(OUT, exist_ok=True)
MIN_VISIT, GAP_D, MAXSPAN, WIN = 15, 20.0, 40.0, 30.0          # Track 4's visit rules (build4 / build_patch)
PER_SLOT = 2                                                     # the website ingests 2 exposures per (visit, detector)
MATCH_ARCSEC = 6.0
bundle = serve.load_model(force=True)


# Data files (rows.json) store full paths written before the 30 Nov 2026 reorganisation (e.g. spherex-ml/sandbox_v16/...).
# The files themselves are not edited: an old path is translated to the folder's new place when it is read.
_MOVED = {"sandbox_v16": "v16", "repo_v16": "v16", "track2": "v17", "track3": "v17", "track4": "v18", "track5": "v18", "track6": "v18"}


def _moved(p):
    if not p or os.path.exists(p):
        return p
    q = str(p).replace("\\", "/")
    i = q.lower().find("/spherex-ml/")
    if i < 0:
        return p
    head, rest = q[:i + len("/spherex-ml/")], q[i + len("/spherex-ml/"):]
    top = rest.split("/", 1)[0]
    return head + _MOVED[top] + "/" + rest if top in _MOVED else p


def load_meta(patch):            # copy of track4/scripts/build4.load_meta, so visit numbers match realexam8 "pair"
    p = os.path.join(T4, "cache", patch, "rows.json")
    if os.path.exists(p):
        J = json.load(open(p))
    else:
        J = json.load(open(os.path.join(FULL, patch, "rows.json")))
        for r in J["rows"]:
            r["file"] = os.path.join(FULL, patch, r["file"]); r["coll"] = "spherex_dr1"
    ex = []
    for r in J["rows"]:
        r["file"] = _moved(r["file"])
        if not os.path.exists(r["file"]):
            continue
        try:
            h = fits.getheader(r["file"], "IMAGE")
        except Exception:
            continue
        ex.append(dict(path=r["file"], mjd=float(h.get("MJD-AVG") or r["t_min"]), det=int(h["DETECTOR"]),
                       crpa=(float(h["CRPIX1A"]), float(h["CRPIX2A"])), obs=r["obs_id"], band=r["band"], coll=r.get("coll", "")))
    ex.sort(key=lambda e: e["mjd"])
    g, last = -1, None
    for e in ex:
        if last is None or e["mjd"] - last > GAP_D:
            g += 1
        e["gvisit"] = g; last = e["mjd"]
    v = -1
    for gv in range(g + 1):
        E = [e for e in ex if e["gvisit"] == gv]
        span = E[-1]["mjd"] - E[0]["mjd"]
        if span <= MAXSPAN:
            v += 1
            for e in E:
                e["visit"] = v
            continue
        w = np.floor((np.array([e["mjd"] for e in E]) - E[0]["mjd"]) / WIN).astype(int)
        grp, cur, size = {}, 0, 0
        for i in sorted(set(w)):
            if size >= MIN_VISIT:
                cur += 1; size = 0
            grp[i] = cur; size += int((w == i).sum())
        if size < MIN_VISIT and cur > 0:
            for i in grp:
                if grp[i] == cur:
                    grp[i] = cur - 1
            cur -= 1
        for e, wi in zip(E, w):
            e["visit"] = v + 1 + grp[wi]
        v += cur + 1
    return J, ex


def lnlam(e, ra, dec):
    """ln wavelength (um) exposure e sees at (ra, dec) -- Track 2's lnlam_at with the repo's LVF tables."""
    with fits.open(e["path"]) as h:
        w = WCS(h["IMAGE"].header)
    x, y = w.all_world2pix([ra], [dec], 0, quiet=True)
    X = (x[0] + 1) - e["crpa"][0]; Y = (y[0] + 1) - e["crpa"][1]
    xs, ys, lam = lvf._tables()[e["det"]]
    if not (1 <= X <= 2040 and 1 <= Y <= 2040):
        return np.nan
    i = int(np.clip(np.searchsorted(ys, Y) - 1, 0, len(ys) - 2)); j = int(np.clip(np.searchsorted(xs, X) - 1, 0, len(xs) - 2))
    ty = (Y - ys[i]) / (ys[i + 1] - ys[i]); tx = (X - xs[j]) / (xs[j + 1] - xs[j])
    val = ((1 - ty) * (1 - tx) * lam[i, j] + (1 - ty) * tx * lam[i, j + 1] + ty * (1 - tx) * lam[i + 1, j] + ty * tx * lam[i + 1, j + 1])
    return float(np.log(val)) if val > 0 else np.nan


def website_groups(ex, va, vb):
    """Per detector: the reference wavelength minimising the worse visit's mismatch, then the PER_SLOT
    exposures of each visit closest to it (step1 + lvf.matched_choice behaviour)."""
    groups, worst = {va: [], vb: []}, []
    for d in range(1, 7):
        A = [e for e in ex if e["visit"] == va and e["det"] == d and np.isfinite(e["lc"])]
        B = [e for e in ex if e["visit"] == vb and e["det"] == d and np.isfinite(e["lc"])]
        if not A or not B:
            continue
        best = None
        for ref in sorted({e["lc"] for e in A + B}):
            wst = max(min(abs(e["lc"] - ref) for e in A), min(abs(e["lc"] - ref) for e in B))
            if best is None or wst < best[1]:
                best = (ref, wst)
        ref = best[0]; worst.append(best[1])
        for v, P in ((va, A), (vb, B)):
            for e in sorted(P, key=lambda e: abs(e["lc"] - ref))[:PER_SLOT]:
                groups[v].append(dict(path=e["path"], band=f"SPHEREx-D{d}", mjd=e["mjd"], obs_id=e["obs"],
                                      index=len(groups[v]), epoch=v, lc=e["lc"]))
    return groups, worst


def run(patch):
    t0 = time.time()
    lab = np.load(os.path.join(T4, "realexam8", f"{patch}.npz"), allow_pickle=True)
    L = lab["label4"].astype(str); keep = np.isin(L, ["changed_real", "steady", "catalogued_quiet"])
    if not keep.any():
        return None
    # visit pairs only ("3-11"); Track 4's phase-targeted sets ("ph:OGLE-...") mix exposures from several
    # visits, which the website never does, so they have no website-path equivalent
    pairs = sorted(k for k in set(lab["pair"].astype(str)[keep]) if re.fullmatch(r"\d+-\d+", k))
    J, ex = load_meta(patch)
    ra0, dec0 = J["ra"], J["dec"]
    for e in ex:
        try:
            e["lc"] = lnlam(e, ra0, dec0)
        except Exception:
            e["lc"] = np.nan
    cat = json.load(open(os.path.join(ROOT, "v17", "track2", "catalogs", f"{patch}.json")))
    nvis = 1 + max(e["visit"] for e in ex)
    field = dict(target=patch, meta={"meta": {"ra": ra0, "dec": dec0}}, ra=ra0, dec=dec0, npix=int(config.NPIX),
                 pixscale=float(config.PIXSCALE_ARCSEC), wcs=make_target_wcs(ra0, dec0, npix=int(config.NPIX)),
                 catalogs=cat.get("repo") or {}, exposures=[],
                 epoch_mjd={v: float(np.mean([e["mjd"] for e in ex if e["visit"] == v])) for v in range(nvis)})
    rows, pinfo = [], []
    for key in pairs:
        va, vb = (int(x) for x in key.split("-"))
        groups, worst = website_groups(ex, va, vb)
        if len(groups[va]) < 2 or len(groups[vb]) < 2:
            pinfo.append({"pair": key, "dropped": "few exposures"}); continue
        try:
            stacks, noise_maps, excluded, n_bands, extras = harness.coadd(field, groups)
            psf = harness.psf_from_extras(extras, [va, vb], [x["path"] for x in groups[va] + groups[vb]], field["pixscale"])
            s1, s2 = harness.scalar_noise(noise_maps[va]), harness.scalar_noise(noise_maps[vb])
            D, S = harness.subtract(stacks[va], stacks[vb], s1, s2, psf)
            dt = harness.dt_years(field, va, vb)
            dets = harness.detect(S, dt, None, field["pixscale"])
        except Exception as exc:
            pinfo.append({"pair": key, "dropped": f"{type(exc).__name__}: {exc}"}); continue
        for d in dets:
            d["epochs"] = (va, vb)
        ctx = harness.make_ctx(field, stacks, noise_maps, excluded, n_bands, va, vb, D, S, dets, psf, extras=extras)
        ctx["dt_years"] = dt; ctx["raw_catalogs"] = field["catalogs"]
        pinfo.append({"pair": key, "n_a": len(groups[va]), "n_b": len(groups[vb]), "n_det": len(dets),
                      "worst_dlnlam_centre": round(float(max(worst)), 4) if worst else None})
        if not dets:
            continue
        serve.score_detections(dets, ctx, bundle)
        F, on_star = v18.vectors(dets, ctx)
        X = v19feat.extra(dets, ctx, groups, va, vb)
        m = lab["pair"].astype(str) == key
        lra, ldec, ll, lsu = lab["ra"][m].astype(float), lab["dec"][m].astype(float), L[m], lab["star_uid"].astype(str)[m]
        for d, f, st, xe in zip(dets, F, on_star, X):
            p = harness.detection_position(d)
            if p is None:
                continue
            ra, dec = (float(v) for v in field["wcs"].pixel_to_world_values(p[1], p[0]))
            sep = np.hypot((lra - ra) * np.cos(np.radians(dec)), ldec - dec) * 3600 if len(lra) else np.array([])
            j = int(np.argmin(sep)) if len(sep) else -1
            hit = j >= 0 and sep[j] < MATCH_ARCSEC
            rows.append({"patch": patch, "pair": key, "ra": ra, "dec": dec, "kind": d.get("kind"), "snr": d.get("snr"),
                         "p": (d.get("ml") or {}).get("real_bogus"), "on_star": bool(st),
                         "label": ll[j] if hit else "unlabelled", "star_uid": lsu[j] if hit else "",
                         "sep": float(sep[j]) if hit else None,
                         "F": [None if not np.isfinite(x) else float(x) for x in f],
                         "X": [None if not np.isfinite(x) else float(x) for x in xe]})
    json.dump({"patch": patch, "pairs": pinfo, "rows": rows}, open(os.path.join(OUT, f"a4_{patch}.json"), "w"))
    n = {k: sum(r["label"] == k for r in rows) for k in ("changed_real", "steady", "catalogued_quiet")}
    print(f"{patch:16s} pairs={len(pairs):3d} dets={len(rows):5d} {n} [{time.time() - t0:.0f}s]", flush=True)


if __name__ == "__main__":
    patches = sys.argv[1:] or sorted(os.path.basename(p)[:-4] for p in glob.glob(os.path.join(T4, "realexam8", "*.npz")))
    for p in patches:
        try:
            run(p)
        except Exception as exc:
            print(p, "FAILED", type(exc).__name__, exc, flush=True)
    print("done")
