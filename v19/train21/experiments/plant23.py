"""S7 (adv22 fix): planted brightness changes that look like real ones -- the WHOLE star changes, not a 2.2-px disc.

Why plant22 failed (results/adv22*.json): a model told plants from real changes with AUC 0.99 (0.91 from the difference-
image shape alone).  Causes: (1) only the light inside 2.2 px was scaled, so the change had no PSF wings; (2) no extra
photon noise; (3) plants sat only on faint, blue, unmasked stars while real changes are mostly bright red masked giants.

How a change is planted now (inside step2_coadd.load_exposure_full, so all three stacks and the website path see it):
  * PSF shape per exposure, measured from that exposure: a pixel-integrated circular Moffat fitted jointly to up to 15
    isolated, non-variable Gaia stars (G 9.5-14.5) of the cut-out (bad pixels = step2 BAD_BITS left out).
    (The cut-outs carry no EPSF table, so the instrument PSF is not available here.)
  * host flux: least-squares fit of that PSF (flux, background, sub-pixel centre) to the host star.
  * change (PLANT_SHAPE=share, default since pilot 1 failed adv23 at 0.875): the REAL image is the shape -- each
    pixel's light above background is split between the Gaia stars of the box by PSF-weighted flux and only the host's
    share is scaled by f (below 2 sigma the fitted model is used instead, so noise is not scaled); hosts need only be
    the brightest Gaia star within PLANT_HOST_ISO = 6" (crowded hosts allowed).  PLANT_SHAPE=moffat = pilot 1:
    img += f * F * PSF over a 13 x 13 native-pixel box (wings included).  Both add Poisson-like noise for
    brightening (variance slope fitted from the exposure's VARIANCE vs IMAGE); VARIANCE updated the same way.
  * hosts (per visit pair, up to N_PLANT, >= 30" apart, no website detection of that pair within 20"; never in a variable
    catalogue, the brightest Gaia star within 12"):
      half "ordinary"  G 11-19, any colour;          |f| log-uniform 0.10-1.0 (60% up / 40% down)
      half "lookalike" red (BP-RP >= 2) or bright (G < 11), G >= 6; f drawn from the REAL catalogued changes'
                       fractional-change spread (40% fading, median +13%, 95% < +225%), |f| >= 0.10
Output out/p23_<patch>.json (rows label "planted", host, plant_f, plant_epoch).  usage (repo venv): python plant23.py patches"""
import os as _os, sys as _sys; _sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))  # run from experiments/: modules and data live in train21/
import json, os, sys, time, zlib
import numpy as np
from astropy.io import fits

sys.argv, _ARGS = sys.argv[:1], sys.argv[1:]
import a21_website as A                                    # noqa: E402
import step2_coadd as S2C                                  # noqa: E402

N_PLANT, MIN_SEP, AVOID, HB = 30, 30.0, 20.0, 6
PLANT = {}                                                 # normcase(abs path) -> [(ra, dec, f, seed)]
SHAPE_STARS = []                                           # (ra, dec) of PSF-shape stars of the current field
_SHAPE = {}                                                # path -> (alpha, beta, k_var) cache
_orig = S2C.load_exposure_full
SHAPE_MODE = os.environ.get("PLANT_SHAPE", "share")       # "share" (v2: real image, host's share) | "moffat" (v1)
HOST_ISO = float(os.environ.get("PLANT_HOST_ISO", 6.0))   # host = brightest Gaia star within this radius (arcsec)
GAIA_ALL = None                                            # (ra, dec, gmag) arrays of the field, for neighbour shares


def _neighbours(ra, dec, r_as=40.0):
    """Gaia stars within r_as of the host (not the host): (ra, dec, mag difference to the host)."""
    gr, gd, gm = GAIA_ALL
    c = np.cos(np.radians(dec))
    sep = np.hypot((gr - ra) * c, gd - dec) * 3600
    h = int(np.argmin(sep)); gh = gm[h]
    return [(gr[j], gd[j], gm[j] - gh) for j in np.where((sep < r_as) & (sep > 1.0))[0]]


REAL_F = None                                             # real catalogued changes' fractional changes (lookalike draw)


def _key(p):
    return os.path.normcase(os.path.abspath(p))


def moffat_pix(xx, yy, x0, y0, alpha, beta, sub=4):
    """Pixel-integrated, unit-flux circular Moffat on pixel centres xx, yy."""
    o = (np.arange(sub) + 0.5) / sub - 0.5
    tot = np.zeros(np.shape(xx), float)
    for dy in o:
        for dx in o:
            r2 = (xx + dx - x0) ** 2 + (yy + dy - y0) ** 2
            tot += (beta - 1) / (np.pi * alpha ** 2) * (1 + r2 / alpha ** 2) ** (-beta)
    return tot / sub ** 2


def _boxes(img, good, wcs, radec):
    ny, nx = img.shape; out = []
    for ra, dec in radec:
        try:
            x, y = wcs.all_world2pix([[ra, dec]], 0, quiet=True)[0]
        except Exception:
            continue
        if not (HB <= x <= nx - HB - 1 and HB <= y <= ny - HB - 1):
            continue
        y0, x0 = int(round(y)), int(round(x))
        sl = (slice(y0 - HB, y0 + HB + 1), slice(x0 - HB, x0 + HB + 1))
        yy, xx = np.mgrid[y0 - HB:y0 + HB + 1, x0 - HB:x0 + HB + 1]
        out.append((sl, xx, yy, x, y, good[sl]))
    return out


def fit_star(box, m, xx, yy, x, y, alpha, beta):
    """(flux, bg, x0, y0) of one star with a fixed PSF shape: linear in (flux, bg) on a small centre grid."""
    best = None
    for dx in np.linspace(-0.5, 0.5, 5):
        for dy in np.linspace(-0.5, 0.5, 5):
            P = moffat_pix(xx, yy, x + dx, y + dy, alpha, beta)
            M = np.column_stack([P[m], np.ones(m.sum())])
            c, *_ = np.linalg.lstsq(M, box[m], rcond=None)
            r = float(((box[m] - M @ c) ** 2).sum())
            if best is None or r < best[0]:
                best = (r, c[0], c[1], x + dx, y + dy)
    return best[1:]


def shape(img, good, wcs, var):
    """Moffat (alpha, beta) of this exposure from the field's shape stars, and the variance slope k (var ~ a + k img)."""
    from scipy.optimize import least_squares
    sd = np.sqrt(np.where(np.isfinite(var) & (var > 0), var, np.nan)) if var is not None else None
    B = []
    for sl, xx, yy, x, y, m in _boxes(img, good, wcs, SHAPE_STARS):
        r = np.hypot(xx - x, yy - y)
        if not m[r <= 1.5].all():                          # saturated / bad core: skip
            continue
        mm = m & (r <= 3.5)
        if sd is not None:
            mm &= np.isfinite(sd[sl])
        if mm.sum() >= 25:
            B.append((sl, xx, yy, x, y, mm))
        if len(B) >= 15:
            break
    alpha, beta = 1.2, 2.5
    if len(B) >= 3:
        def res(p):
            a, bt = p[0], p[1]; out = []
            for (sl, xx, yy, x, y, m), (dx, dy) in zip(B, p[2:].reshape(-1, 2)):
                P = moffat_pix(xx, yy, x + dx, y + dy, a, bt, sub=3)
                M = np.column_stack([P[m], np.ones(m.sum())]); bx = img[sl][m]
                c, *_ = np.linalg.lstsq(M, bx, rcond=None)
                e = sd[sl][m] if sd is not None else np.full(m.sum(), np.std(bx) + 1e-9)
                out.append((bx - M @ c) / e)
            return np.concatenate(out)
        try:
            p0 = np.r_[alpha, beta, np.zeros(2 * len(B))]
            lo = np.r_[0.3, 1.5, -np.ones(2 * len(B))]; hi = np.r_[4.0, 8.0, np.ones(2 * len(B))]
            fit = least_squares(res, p0, bounds=(lo, hi), max_nfev=80, loss="soft_l1", f_scale=3.0)
            if 0.31 < fit.x[0] < 3.99 and 1.51 < fit.x[1] < 7.99:   # at a bound = not trusted, keep the default
                alpha, beta = fit.x[:2]
        except Exception:
            pass
    k = 0.0
    m = good & np.isfinite(var) & (var > 0)
    if m.sum() > 200:
        hiq = img > np.nanpercentile(img[m], 70)
        mm = m & hiq
        if mm.sum() > 50:
            k = float(max(np.polyfit(img[mm], var[mm], 1)[0], 0.0))
    return float(alpha), float(beta), k


def _planted_load(source, target_radec=None):
    ex = _orig(source, target_radec=target_radec)
    pl = PLANT.get(_key(source)) if isinstance(source, str) else None
    if not pl:
        return ex
    img, wcs = ex["img"], ex["wcs"]
    flags = ex.get("flags"); var = ex.get("var")
    good = np.isfinite(img) & (((flags & S2C.BAD_BITS) == 0) if flags is not None else True)
    kk = _key(source)
    if kk not in _SHAPE:
        _SHAPE[kk] = shape(img, good, wcs, var if var is not None else np.full(img.shape, np.nan))
    alpha, beta, k = _SHAPE[kk]
    for ra, dec, f, seed in pl:
        bx = _boxes(img, good, wcs, [(ra, dec)])
        if not bx:
            continue
        sl, xx, yy, x, y, m = bx[0]
        if m.sum() < 20:
            continue
        F, bg, x0, y0 = fit_star(img[sl], m, xx, yy, x, y, alpha, beta)
        if not np.isfinite(F) or F <= 0:
            continue
        if SHAPE_MODE == "share":
            # v2: the REAL image is the star's shape.  Each pixel's star light (box - bg) is split between the Gaia stars
            # in the box by their PSF-weighted fluxes; only the host's share is scaled by f.
            Ph = moffat_pix(xx, yy, x0, y0, alpha, beta); tot = Ph.copy()
            for nra, ndec, dmag in _neighbours(ra, dec):
                try:
                    nx_, ny_ = wcs.all_world2pix([[nra, ndec]], 0, quiet=True)[0]
                except Exception:
                    continue
                tot += 10 ** (-0.4 * dmag) * moffat_pix(xx, yy, nx_, ny_, alpha, beta)
            share = Ph / np.maximum(tot, 1e-30)
            light = np.where(np.isfinite(img[sl]), img[sl] - bg, 0.0)
            # where the star's model light is below the noise, use the model (scaling noise would double it)
            model = F * Ph
            sdv = np.sqrt(var[sl]) if var is not None else np.full(model.shape, np.nanstd(light))
            light = np.where(model > 2 * np.nan_to_num(sdv, nan=np.inf), light * share, model)
            add = f * light
        else:
            add = f * F * moffat_pix(xx, yy, x0, y0, alpha, beta)
        if f > 0 and k > 0:                                  # brighter star = more photons = more noise
            rng = np.random.default_rng(seed)
            nv = np.clip(k * add, 0, None)
            add = add + rng.normal(0, 1, add.shape) * np.sqrt(nv)
            if var is not None:
                var[sl] += nv
        img[sl] += add
    ex["img"] = img
    if var is not None:
        ex["var"] = var
    return ex


S2C.load_exposure_full = _planted_load


def pools(cat, ra0, dec0, half=0.07):
    """Gaia stars of the cut-out in no variable catalogue, brightest within 12": ordinary / lookalike hosts, shape stars."""
    from scipy.spatial import cKDTree
    G = [s for s in (cat.get("repo") or {}).get("gaia") or [] if s.get("gmag") is not None]
    if not G:
        return None, None, []
    c0 = np.cos(np.radians(dec0))
    ra = np.array([s["ra"] for s in G]); de = np.array([s["dec"] for s in G]); g = np.array([s["gmag"] for s in G], float)
    bp = np.array([s.get("bpmag") if s.get("bpmag") is not None else np.nan for s in G], float)
    rp = np.array([s.get("rpmag") if s.get("rpmag") is not None else np.nan for s in G], float)
    col = bp - rp
    xy = np.column_stack([(ra - ra0) * c0, de - dec0]) * 3600
    tree = cKDTree(xy)
    def wise_var(v):                                     # AllWISE var_flg digit (W1, W2) >= 7 = likely variable
        return any(ch.isdigit() and int(ch) >= 7 for ch in str(v.get("var_flg") or "")[:2])
    # 'wvar' lists EVERY WISE source with its var_flg (plant22 excluded them all -> only faint hosts): use flag >= 7 only
    var = [v for kk in ("vsx", "gvari", "asassn", "wvar") for v in cat.get(kk) or []
           if v.get("ra") is not None and v.get("dec") is not None and (kk != "wvar" or wise_var(v))]
    vxy = np.array([[(v["ra"] - ra0) * c0 * 3600, (v["dec"] - dec0) * 3600] for v in var]) if var else np.zeros((0, 2))
    vt = cKDTree(vxy) if len(vxy) else None
    inside = (np.abs(xy[:, 0]) < half * 3600) & (np.abs(xy[:, 1]) < half * 3600)
    ordi, look, shp = [], [], []
    for i in np.where(inside)[0]:
        if G[i].get("var_flag") == "VARIABLE" or (vt is not None and vt.query_ball_point(xy[i], 3.0)):
            continue
        nb12 = [j for j in tree.query_ball_point(xy[i], HOST_ISO) if j != i and g[j] < g[i]]
        if 9.5 <= g[i] <= 14.5 and not [j for j in tree.query_ball_point(xy[i], 15.0) if j != i and g[j] < g[i] + 1.5]:
            shp.append((float(ra[i]), float(de[i])))
        if nb12:
            continue
        if 11 <= g[i] <= 19:
            ordi.append(i)
        if g[i] >= 6 and (g[i] < 11 or (np.isfinite(col[i]) and col[i] >= 2.0)):
            look.append(i)
    mk = lambda ix: dict(ra=ra[ix], dec=de[ix], g=g[ix], bprp=col[ix], uid=np.array([str(G[i]["source_id"]) for i in ix]))
    return mk(np.array(ordi, int)), mk(np.array(look, int)), shp


def draw_f(host, rng):
    if host == "lookalike" and REAL_F is not None and len(REAL_F):
        for _ in range(100):
            f = float(rng.choice(REAL_F))
            if abs(f) >= 0.10:
                return float(np.clip(f, -0.7, 3.0))
    sign = 1 if rng.random() < 0.6 else -1
    return float(np.exp(rng.uniform(np.log(0.10), np.log(1.0 if sign > 0 else 0.7)))) * sign


def choose(pool, host, nmax, dets_pair, taken, rng):
    if pool is None or not len(pool["ra"]):
        return []
    ra, de, g, col = pool["ra"], pool["dec"], pool["g"], pool["bprp"]
    c = np.cos(np.radians(np.median(de)))
    D = np.array(dets_pair) if len(dets_pair) else np.zeros((0, 2))
    gb = np.digitize(g, [11, 14, 16, 17.5]); cb = np.where(np.isfinite(col), np.digitize(col, [1.0, 2.0, 3.0]), 1)
    bins = {}
    for k in range(len(ra)):
        if len(D) and (np.hypot((D[:, 0] - ra[k]) * c, D[:, 1] - de[k]) * 3600).min() < AVOID:
            continue
        bins.setdefault((gb[k], cb[k]), []).append(k)
    for v in bins.values():
        rng.shuffle(v)
    keys = sorted(bins); rng.shuffle(keys); out = []
    while len(out) < nmax and any(bins[b] for b in keys):
        for b in keys:
            if not bins[b] or len(out) >= nmax:
                continue
            k = bins[b].pop()
            if any(np.hypot((o["ra"] - ra[k]) * c, o["dec"] - de[k]) * 3600 < MIN_SEP for o in taken + out):
                continue
            out.append(dict(ra=float(ra[k]), dec=float(de[k]), f=draw_f(host, rng), gmag=float(g[k]), host=host,
                            bprp=None if not np.isfinite(col[k]) else float(col[k]), uid=str(pool["uid"][k])))
    return out


def real_f():
    """Fractional changes of the real catalogued changes (training fields only) -- the lookalike change spread."""
    # results/real_f.json: frac_change (der2) of every changed_real row of the TRAINING fields (written with train22's
    # vec(); the locked test fields are left out)
    return np.array(json.load(open(os.path.join(A.T21, "results", "real_f.json"))), float)


def run(patch):
    global SHAPE_STARS, REAL_F
    t0 = time.time()
    rng = np.random.default_rng(zlib.crc32(("p23" + patch).encode()))
    lab_f, stt_f, cache_dir, cat_f = A.where(patch)
    a21 = os.path.join(A.OUT, f"a21_{patch}.json")
    if not os.path.exists(a21):
        print(patch, "no a21 output yet"); return
    if REAL_F is None:
        REAL_F = real_f()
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
    global GAIA_ALL
    GG = [s for s in (cat.get("repo") or {}).get("gaia") or [] if s.get("gmag") is not None]
    GAIA_ALL = (np.array([s["ra"] for s in GG], float), np.array([s["dec"] for s in GG], float),
                np.array([s["gmag"] for s in GG], float))
    ordi, look, SHAPE_STARS = pools(cat, ra0, dec0)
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
        dp = det_by_pair.get(key, [])
        P = choose(look, "lookalike", N_PLANT // 2, dp, [], rng)
        P += choose(ordi, "ordinary", N_PLANT - len(P), dp, P, rng)
        if not P:
            continue
        PLANT.clear()
        for p in P:
            p["epoch"] = int(va if rng.random() < 0.5 else vb); p["pair"] = key
            for x in groups[p["epoch"]]:
                PLANT.setdefault(_key(x["path"]), []).append((p["ra"], p["dec"], p["f"], int(rng.integers(1 << 30))))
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
                         "label": "planted", "how": "plant23", "host": p["host"],
                         "star_uid": f"plant:{patch}:{key}:{p['uid']}", "vclass": "none",
                         "gmag": p["gmag"], "bprp": p["bprp"], "sep": s, "plant_f": p["f"], "plant_epoch": p["epoch"],
                         "F": [None if not np.isfinite(x) else float(x) for x in f],
                         "X": [None if not np.isfinite(x) else float(x) for x in xe]})
    shp = {k: v for k, v in _SHAPE.items()}
    json.dump({"patch": patch, "pairs": pinfo, "plants": plants, "rows": rows,
               "psf_shapes": [[round(a, 3), round(b, 3), k] for a, b, k in shp.values()]},
              open(os.path.join(A.OUT, f"p23_{patch}.json"), "w"))
    _SHAPE.clear()
    nf = sum(p["detected"] for p in plants)
    print(f"{patch:16s} plants {len(plants):4d} detected {nf:4d} rows {len(rows):4d} [{time.time() - t0:.0f}s]", flush=True)


if __name__ == "__main__":
    for p in _ARGS:
        if "--force" not in _ARGS and os.path.exists(os.path.join(A.OUT, f"p23_{p}.json")):
            continue
        if not p.startswith("--"):
            run(p)
    print("done")
