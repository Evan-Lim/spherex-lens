"""S2 (audit22 P21/P23/P26): planted brightness changes on real stars, through the exact website path (all/blue/red stacks).

Why: every real "changed" label is a catalogued variable (P21), faint changes are missed (P23) and crowded clusters are
hard (P26).  Planting changes on ordinary steady stars of every brightness, colour and crowding gives changes the
catalogues can't bias.

How a change is planted (so it looks like a real one, not like a synthetic blob):
  * per visit pair, up to N_PLANT Gaia stars of the cut-out: G 11-19, in no variable catalogue (VSX, Gaia classes /
    variability flag, ASAS-SN, WISE), the brightest Gaia star within 12" (it dominates the aperture), and NO website detection of that
    pair within 20" (the website path saw no change there); >= 30" apart; spread over G x BP-RP
  * each gets a fractional change f: |f| log-uniform in [0.10, 1.0] (the same >= 10% definition as the real labels),
    60% brightening, 40% fading (|f| <= 0.7), in one randomly chosen visit of the pair
  * while each exposure of that visit is read (step2_coadd.load_exposure_full, patched), the star's own light inside a
    2.2-pixel radius (minus the local annulus background) is multiplied by (1 + f).  The star's real PSF, sampling and
    neighbours are kept; all three stacks see the same change.
Rows: website-path detections within 6" of a planted star -> label "planted" (y=1) with the full v18 + v19 + stack
inputs, plant_f, plant_epoch.  Every plant is listed with detected yes/no (detection-stage recall).
Output: out/p22_<patch>.json.  usage (repo venv):  python plant22.py [patches...]"""
import os as _os, sys as _sys; _sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))  # run from experiments/: modules and data live in train21/
import json, os, sys, time, zlib
import numpy as np

sys.argv, _ARGS = sys.argv[:1], sys.argv[1:]
import a21_website as A                                    # noqa: E402  (website path, label files, model, harness)
import step2_coadd as S2C                                  # noqa: E402

N_PLANT, MIN_SEP, AVOID, R_AP = 30, 30.0, 20.0, 2.2
PLANT = {}                                                 # normcase(abs path) -> [(ra, dec, f)]
_orig = S2C.load_exposure_full


def _key(p):
    return os.path.normcase(os.path.abspath(p))


def _planted_load(source, target_radec=None):
    ex = _orig(source, target_radec=target_radec)
    pl = PLANT.get(_key(source)) if isinstance(source, str) else None
    if pl:
        img, wcs, flags = ex["img"], ex["wcs"], ex.get("flags")
        ny, nx = img.shape
        yy, xx = np.mgrid[0:ny, 0:nx]
        for ra, dec, f in pl:
            try:
                x, y = wcs.all_world2pix([[ra, dec]], 0, quiet=True)[0]
            except Exception:
                continue
            if not (6 <= x <= nx - 7 and 6 <= y <= ny - 7):
                continue
            y0, x0 = int(round(y)), int(round(x))
            sl = (slice(y0 - 6, y0 + 7), slice(x0 - 6, x0 + 7))
            d = np.hypot(xx[sl] - x, yy[sl] - y)
            box = img[sl]
            ann = (d > 3.5) & (d < 5.5) & np.isfinite(box)
            ap = (d <= R_AP) & np.isfinite(box)
            if ann.sum() < 8 or ap.sum() < 4:
                continue
            bg = float(np.median(box[ann]))
            box[ap] += f * (box[ap] - bg)                  # star light x (1 + f), background untouched
        ex["img"] = img
    return ex


S2C.load_exposure_full = _planted_load


def gaia_pool(cat, ra0, dec0, half=0.07):
    """Isolated Gaia stars of the cut-out that no variable catalogue lists (VSX, Gaia classes / flag, ASAS-SN, WISE)."""
    from scipy.spatial import cKDTree
    G = [s for s in (cat.get("repo") or {}).get("gaia") or [] if s.get("gmag") is not None]
    if not G:
        return None
    c0 = np.cos(np.radians(dec0))
    ra = np.array([s["ra"] for s in G]); de = np.array([s["dec"] for s in G]); g = np.array([s["gmag"] for s in G], float)
    bp = np.array([s.get("bpmag") if s.get("bpmag") is not None else np.nan for s in G], float)
    rp = np.array([s.get("rpmag") if s.get("rpmag") is not None else np.nan for s in G], float)
    xy = np.column_stack([(ra - ra0) * c0, de - dec0]) * 3600
    tree = cKDTree(xy)
    var = [v for k in ("vsx", "gvari", "asassn", "wvar") for v in cat.get(k) or [] if v.get("ra") is not None and v.get("dec") is not None]
    vxy = np.array([[(v["ra"] - ra0) * c0 * 3600, (v["dec"] - dec0) * 3600] for v in var]) if var else np.zeros((0, 2))
    vt = cKDTree(vxy) if len(vxy) else None
    inside = (np.abs(xy[:, 0]) < half * 3600) & (np.abs(xy[:, 1]) < half * 3600) & (g >= 11) & (g <= 19)
    ok = []
    for i in np.where(inside)[0]:
        if G[i].get("var_flag") == "VARIABLE":
            continue
        if vt is not None and vt.query_ball_point(xy[i], 3.0):
            continue
        nb = [j for j in tree.query_ball_point(xy[i], 12.0) if j != i and g[j] < g[i]]
        if nb:                                             # the star must be the brightest in its aperture
            continue
        ok.append(i)
    ok = np.array(ok, int)
    return dict(ra=ra[ok], dec=de[ok], g=g[ok], bprp=bp[ok] - rp[ok], uid=np.array([str(G[i]["source_id"]) for i in ok]))


def choose(pool, dets_pair, rng):
    """Up to N_PLANT stars of the pool with no website detection of this pair within AVOID, >= MIN_SEP apart,
    spread over G (4 bins) x BP-RP (3 bins) round-robin."""
    if pool is None or not len(pool["ra"]):
        return []
    ra, de, g, col = pool["ra"], pool["dec"], pool["g"], pool["bprp"]
    c = np.cos(np.radians(np.median(de)))
    free = np.ones(len(ra), bool)
    if len(dets_pair):
        D = np.array(dets_pair)
        for k in range(len(ra)):
            if (np.hypot((D[:, 0] - ra[k]) * c, D[:, 1] - de[k]) * 3600).min() < AVOID:
                free[k] = False
    gb = np.digitize(g, [14, 16, 17.5]); cb = np.where(np.isfinite(col), np.digitize(col, [1.0, 2.0]), 1)
    bins = {}
    for k in np.where(free)[0]:
        bins.setdefault((gb[k], cb[k]), []).append(k)
    for v in bins.values():
        rng.shuffle(v)
    keys = sorted(bins); rng.shuffle(keys)
    out = []
    while len(out) < N_PLANT and any(bins[b] for b in keys):
        for b in keys:
            if not bins[b] or len(out) >= N_PLANT:
                continue
            k = bins[b].pop()
            if out and min(np.hypot((o["ra"] - ra[k]) * c, o["dec"] - de[k]) * 3600 for o in out) < MIN_SEP:
                continue
            sign = 1 if rng.random() < 0.6 else -1
            f = float(np.exp(rng.uniform(np.log(0.10), np.log(1.0 if sign > 0 else 0.7)))) * sign
            out.append(dict(ra=float(ra[k]), dec=float(de[k]), f=f, gmag=float(g[k]),
                            bprp=None if not np.isfinite(col[k]) else float(col[k]), uid=str(pool["uid"][k])))
    return out


def run(patch):
    t0 = time.time()
    rng = np.random.default_rng(zlib.crc32(patch.encode()))
    lab_f, stt_f, cache_dir, cat_f = A.where(patch)
    a21 = os.path.join(A.OUT, f"a21_{patch}.json")
    if not os.path.exists(a21):
        print(patch, "no a21 output yet"); return
    lab = np.load(lab_f, allow_pickle=True)
    det_by_pair = {}
    for r in json.load(open(a21))["rows"]:
        det_by_pair.setdefault(r["pair"], []).append((r["ra"], r["dec"]))
    pairs = sorted(k for k in set(lab["pair"].astype(str)) if k.count("-") == 1 and all(p.isdigit() for p in k.split("-")))
    J, ex = A.load_meta(patch, cache_dir)
    ra0, dec0 = J["ra"], J["dec"]
    for e in ex:
        try:
            e["lc"] = A.A4.lnlam(e, ra0, dec0)
        except Exception:
            e["lc"] = np.nan
    cat = json.load(open(cat_f))
    pool = gaia_pool(cat, ra0, dec0)
    nvis = 1 + max(e["visit"] for e in ex)
    field = dict(target=patch, meta={"meta": {"ra": ra0, "dec": dec0}}, ra=ra0, dec=dec0, npix=int(A.config.NPIX),
                 pixscale=float(A.config.PIXSCALE_ARCSEC), wcs=A.make_target_wcs(ra0, dec0, npix=int(A.config.NPIX)),
                 catalogs=cat.get("repo") or {}, exposures=[],
                 epoch_mjd={v: float(np.mean([e["mjd"] for e in ex if e["visit"] == v])) for v in range(nvis)})
    rows, plants, pinfo = [], [], []
    for key in pairs:
        va, vb = (int(x) for x in key.split("-"))
        groups, worst = A.A4.website_groups(ex, va, vb)
        if len(groups[va]) < 2 or len(groups[vb]) < 2:
            continue
        P = choose(pool, det_by_pair.get(key, []), rng)
        if not P:
            continue
        PLANT.clear()
        for p in P:
            p["epoch"] = int(va if rng.random() < 0.5 else vb); p["pair"] = key
            for x in groups[p["epoch"]]:
                PLANT.setdefault(_key(x["path"]), []).append((p["ra"], p["dec"], p["f"]))
        try:
            stacks, noise_maps, excluded, n_bands, extras = A.harness.coadd(field, groups)
            psf = A.harness.psf_from_extras(extras, [va, vb], [x["path"] for x in groups[va] + groups[vb]], field["pixscale"])
            s1, s2 = A.harness.scalar_noise(noise_maps[va]), A.harness.scalar_noise(noise_maps[vb])
            D, S = A.harness.subtract(stacks[va], stacks[vb], s1, s2, psf)
            dt = A.harness.dt_years(field, va, vb)
            dets = A.harness.detect(S, dt, None, field["pixscale"])
            for d in dets:
                d["epochs"] = (va, vb)
            extra, smaps = A.harness.stack_detections(field, groups, va, vb, dets, S_all=S, names=("blue", "red"))
            dets = A.STK.annotate(sorted(dets + extra, key=lambda d: -d["snr"]), {(va, vb): smaps})
        except Exception as exc:
            pinfo.append({"pair": key, "dropped": f"{type(exc).__name__}: {exc}"}); continue
        finally:
            PLANT.clear()
        pos = []
        for d in dets:
            pp = A.harness.detection_position(d)
            pos.append(None if pp is None else tuple(float(v) for v in field["wcs"].pixel_to_world_values(pp[1], pp[0])))
        hit = {}
        for i, p in enumerate(P):
            best = None
            for j, q in enumerate(pos):
                if q is None:
                    continue
                s = float(np.hypot((q[0] - p["ra"]) * np.cos(np.radians(p["dec"])), q[1] - p["dec"]) * 3600)
                if s < A.MATCH and (best is None or s < best[1]):
                    best = (j, s)
            p["detected"] = best is not None
            p["snr"] = float(dets[best[0]]["snr"]) if best else None
            if best:
                hit[best[0]] = (i, best[1])
        plants += P
        pinfo.append({"pair": key, "n_plants": len(P), "n_found": len(hit), "n_det": len(dets)})
        if not hit:
            continue
        ctx = A.harness.make_ctx(field, stacks, noise_maps, excluded, n_bands, va, vb, D, S, dets, psf, extras=extras)
        ctx["dt_years"] = dt; ctx["raw_catalogs"] = field["catalogs"]
        sel = sorted(hit)
        sd = [dets[j] for j in sel]
        A.serve.score_detections(sd, ctx, A.bundle)
        F, on_star = A.v18.vectors(sd, ctx)
        X = A.v19feat.extra(sd, ctx, groups, va, vb)
        for d, f, st, xe, j in zip(sd, F, on_star, X, sel):
            i, s = hit[j]; p = P[i]
            rows.append({"patch": patch, "pair": key, "ra": pos[j][0], "dec": pos[j][1], "kind": d.get("kind"), "snr": d.get("snr"),
                         "stack": d.get("stack", "all"), "stack_s": d.get("stack_s") or {},
                         "p": (d.get("ml") or {}).get("real_bogus"), "on_star": bool(st),
                         "label": "planted", "how": "plant22", "star_uid": f"plant:{patch}:{key}:{p['uid']}", "vclass": "none",
                         "gmag": p["gmag"], "bprp": p["bprp"], "sep": s, "plant_f": p["f"], "plant_epoch": p["epoch"],
                         "F": [None if not np.isfinite(x) else float(x) for x in f],
                         "X": [None if not np.isfinite(x) else float(x) for x in xe]})
    json.dump({"patch": patch, "pairs": pinfo, "plants": plants, "rows": rows}, open(os.path.join(A.OUT, f"p22_{patch}.json"), "w"))
    nf = sum(p["detected"] for p in plants)
    print(f"{patch:16s} plants {len(plants):4d} detected {nf:4d} rows {len(rows):4d} [{time.time() - t0:.0f}s]", flush=True)


if __name__ == "__main__":
    for p in _ARGS:
        if "--force" not in _ARGS and os.path.exists(os.path.join(A.OUT, f"p22_{p}.json")):
            continue
        if not p.startswith("--"):
            run(p)
    print("done")
