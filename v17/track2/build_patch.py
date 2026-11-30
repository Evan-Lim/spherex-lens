"""realexam7 builder for ONE patch (Track 2 of v17).

For every visit pair of the patch:
  * wavelength-matched co-adds (per detector, exposures paired by the LVF wavelength they see at the
    patch centre) -> repo ZOGY -> detections with positions -> the v16 feature blocks
    (X = 22 production features, stamps 4x21x21, CF = 10 field-context, COL = 9 colour numbers);
  * an independent measurement for labels: per-star wavelength-matched differential photometry on
    the individual exposures (pairs matched at the STAR's own wavelength), split into two halves of
    disjoint exposures (E2): half A gives the label, half B a separate 'matched change' number.
Labels (L2/L3/L4): changed_real / steady / catalogued_quiet / grey_zone (+ none), soft weight,
provenance of the catalogues that call the star variable.
    python build_patch.py <patch>          -> realexam7/<patch>.npz, logs/<patch>.json
"""
import glob, json, os, sys, time, traceback, warnings
import numpy as np

warnings.filterwarnings("ignore")
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = r"C:/Users/User/spherex-ml"
REPO = os.path.join(ROOT, "v16", "repo_v16")
FULL = os.path.join(ROOT, "v16", "sandbox_v16", "mlsandbox", "fullcache")
sys.path.insert(0, REPO)
os.chdir(REPO)                                   # config / data paths relative to the repo
from astropy.io import fits
from astropy.wcs import WCS
from scipy.spatial import cKDTree

import config
from step2_coadd import PHOT_BAD_BITS, make_target_wcs
from spherexlens.eval import harness
from spherexlens.ingest import lvf
from spherexlens.ml import v16 as V
from spherexlens.ml.features import FEATURE_NAMES, extract_features

OUT = os.path.join(HERE, "realexam7"); LOG = os.path.join(HERE, "logs")
os.makedirs(OUT, exist_ok=True); os.makedirs(LOG, exist_ok=True)
TOL = 0.006                       # |d ln lambda| for a matched exposure pair (lvf accuracy ~0.3 %)
MIN_VISIT = 15                    # exposures; slivers of a few frames are skipped
GAP_D = 20.0                      # days between visits
KIND = {"dipole": 0, "monopole": 1, "monopole_negative": 2}
SRC = {"gaia": 21, "vsx": 22, "unl": 25, "steady": 26, "asassn": 27, "wise": 28}


# ---------------------------------------------------------------- exposures + visits
def load_meta(patch):
    J = json.load(open(os.path.join(FULL, patch, "rows.json")))
    ex = []
    for r in J["rows"]:
        p = os.path.join(FULL, patch, r["file"])
        if not os.path.exists(p):
            continue
        try:
            h = fits.getheader(p, "IMAGE")
        except Exception:
            continue
        ex.append(dict(path=p, mjd=float(h.get("MJD-AVG") or r["t_min"]), det=int(h["DETECTOR"]),
                       crpa=(float(h["CRPIX1A"]), float(h["CRPIX2A"])), obs=r["obs_id"], band=r["band"]))
    ex.sort(key=lambda e: e["mjd"])
    v, last = -1, None
    for e in ex:
        if last is None or e["mjd"] - last > GAP_D:
            v += 1
        e["visit"] = v; last = e["mjd"]
    return J, ex


def lnlam_at(e, wcs, ra, dec):
    """ln wavelength (um) the exposure sees at sky positions (vectorised); NaN outside."""
    x, y = wcs.all_world2pix(np.asarray(ra, float), np.asarray(dec, float), 0, quiet=True)
    X = (x + 1) - e["crpa"][0]; Y = (y + 1) - e["crpa"][1]
    xs, ys, lam = lvf._tables()[e["det"]]
    i = np.clip(np.searchsorted(ys, Y) - 1, 0, len(ys) - 2); j = np.clip(np.searchsorted(xs, X) - 1, 0, len(xs) - 2)
    ty = (Y - ys[i]) / (ys[i + 1] - ys[i]); tx = (X - xs[j]) / (xs[j + 1] - xs[j])
    val = ((1 - ty) * (1 - tx) * lam[i, j] + (1 - ty) * tx * lam[i, j + 1] + ty * (1 - tx) * lam[i + 1, j] + ty * tx * lam[i + 1, j + 1])
    ok = (X >= 1) & (X <= 2040) & (Y >= 1) & (Y <= 2040) & (val > 0)
    return np.where(ok, np.log(np.where(val > 0, val, 1)), np.nan), x, y


# ---------------------------------------------------------------- star photometry on single exposures
_YY5, _XX5 = np.mgrid[-2:3, -2:3]
def photometry(ex, stars_ra, stars_dec):
    """F, E (flux, error in MJy/sr * px), L (ln lambda) arrays [nstar, nexp]; NaN when unusable."""
    n, m = len(stars_ra), len(ex)
    F = np.full((n, m), np.nan, np.float32); E = np.full((n, m), np.nan, np.float32); L = np.full((n, m), np.nan, np.float32)
    yy, xx = np.mgrid[-7:8, -7:8]; rr = np.hypot(yy, xx); ann = (rr >= 4) & (rr <= 7)
    for k, e in enumerate(ex):
        try:
            with fits.open(e["path"]) as h:
                img = h["IMAGE"].data.astype(float); fl = h["FLAGS"].data.astype(np.int64); var = h["VARIANCE"].data.astype(float)
                wcs = WCS(h["IMAGE"].header)
        except Exception:
            continue
        ll, x, y = lnlam_at(e, wcs, stars_ra, stars_dec)
        H, W = img.shape
        try:
            fw = float(fits.getheader(e["path"], "IMAGE").get("PSF_FWHM") or 7.4)
        except Exception:
            fw = 7.4
        psig2 = (fw / 2.3548 / 6.15) ** 2 + 1 / 12          # Gaussian PSF (px^2) + pixel-integration term
        xi, yi = np.round(x).astype(int), np.round(y).astype(int)
        inside = (xi >= 7) & (yi >= 7) & (xi < W - 7) & (yi < H - 7) & np.isfinite(ll)
        bad = ((fl & PHOT_BAD_BITS) != 0) | ~np.isfinite(img) | ~(var > 0)
        for s in np.where(inside)[0]:
            Y0, X0 = yi[s], xi[s]
            box = (slice(Y0 - 2, Y0 + 3), slice(X0 - 2, X0 + 3))
            if bad[box].any():
                continue
            cut = img[Y0 - 7:Y0 + 8, X0 - 7:X0 + 8]; cb = bad[Y0 - 7:Y0 + 8, X0 - 7:X0 + 8]
            bgp = cut[ann & ~cb]
            if bgp.size < 20:
                continue
            bg = np.median(bgp); sbg = 1.4826 * np.median(np.abs(bgp - bg))
            # PSF-weighted flux at the exact sub-pixel position (5x5): halves the noise of crowded
            # stars against a plain 5x5 box (phot_test.py: Bulge_East G14-15.5 13 % -> 5 %)
            dyp, dxp = y[s] - Y0, x[s] - X0
            g = np.exp(-((_YY5 - dyp) ** 2 + (_XX5 - dxp) ** 2) / (2 * psig2)); g /= g.sum()
            w2 = (g ** 2).sum()
            F[s, k] = ((img[box] - bg) * g).sum() / w2
            E[s, k] = np.sqrt((g ** 2 * var[box]).sum() + (g.sum() * 1.2533 * sbg) ** 2 / bgp.size) / w2
            L[s, k] = ll[s]
    return F, E, L


def pair_ratio(F, E, L, ex, ia, ib):
    """Per star: fB/fA ratios of exposure pairs matched at the star's own wavelength (same detector).
    The LVF grid steps ~2.2 % per exposure and TOL is 0.6 %, so each exposure has at most one partner
    and the pairs are disjoint.  Pairs (in time order of the A exposure) are dealt alternately to
    half A and half B -> two measurements from disjoint exposures (E2).
    Returns {tag: (ratio, n_pairs)} for tags A, B, all."""
    n = F.shape[0]
    lst = [[] for _ in range(n)]
    dets = sorted({ex[k]["det"] for k in ia} & {ex[k]["det"] for k in ib})
    for d in dets:
        A = [k for k in ia if ex[k]["det"] == d]; B = [k for k in ib if ex[k]["det"] == d]
        if not A or not B:
            continue
        LA, LB = L[:, A], L[:, B]
        dl = np.abs(LA[:, :, None] - LB[:, None, :])
        dl = np.where(np.isfinite(dl), dl, 9)
        jb = dl.argmin(2); best = np.take_along_axis(dl, jb[:, :, None], 2)[:, :, 0]
        fa = F[:, A]; fb = np.take_along_axis(F[:, B], jb, 1)
        ok = (best < TOL) & np.isfinite(fa) & np.isfinite(fb) & (fa > 0)
        r = np.where(ok, fb / np.where(fa > 0, fa, 1), np.nan)
        for s in np.where(ok.any(1))[0]:
            lst[s].extend([(A[i], r[s, i]) for i in np.where(ok[s])[0]])
    out = {}
    for tag in ("A", "B", "all"):
        rat = np.full(n, np.nan); npr = np.zeros(n, int); err = np.full(n, np.nan)
        for s in range(n):
            v = [x for _, x in sorted(lst[s])]
            if tag == "A":
                v = v[0::2]
            elif tag == "B":
                v = v[1::2]
            if v:
                rat[s] = np.median(v); npr[s] = len(v)
                if len(v) >= 3:
                    err[s] = 1.2533 * 1.4826 * np.median(np.abs(np.array(v) - rat[s])) / np.sqrt(len(v)) / max(abs(rat[s]), 1e-6)
        out[tag] = (rat, npr, err)
    return out


def zp_model(lr, bprp, dx, dy, ens):
    """Robust linear model of ln ratio on [1, bp-rp, dx, dy] from ensemble stars; returns prediction fn."""
    m = ens & np.isfinite(lr)
    use_col = m & np.isfinite(bprp)
    if use_col.sum() >= 30:
        Xf = lambda b, x, y: np.column_stack([np.ones_like(x), np.nan_to_num(b, nan=np.nanmedian(bprp[use_col])), x, y])
        msk = use_col.copy()
    elif m.sum() >= 15:
        Xf = lambda b, x, y: np.column_stack([np.ones_like(x), x, y]); msk = m.copy()
    else:
        return None, int(m.sum())
    for _ in range(5):
        beta, *_ = np.linalg.lstsq(Xf(bprp[msk], dx[msk], dy[msk]), lr[msk], rcond=None)
        res = lr - Xf(bprp, dx, dy) @ beta
        s = 1.4826 * np.median(np.abs(res[msk]))
        new = m & (np.abs(res) < 3 * max(s, 1e-3)) & (np.isfinite(bprp) | (Xf(bprp[:1], dx[:1], dy[:1]).shape[1] == 3))
        if new.sum() < 15 or (new == msk).all():
            break
        msk = new
    return (lambda b, x, y: Xf(b, x, y) @ beta), int(msk.sum())


def noise_model(fc, rerr, bright, ordinary, dom):
    """1-sigma of fc per star: robust spread (MAD) of fc among ORDINARY stars of similar own brightness
    (Gaia G as flux; bins widen 1.5x->2.5x->4x until >= 30 stars) in the same crowding group (dominance >= 0.5
    or not).  Not scaled by 1/sqrt(n pairs): matched-pair ratios of one star are correlated (crowding, position,
    pointing), and scaling raised the false-change rate on ordinary stars from ~1-3 % to 8-19 % (fp_check.py).
    Combined in quadrature with the star's own ratio error (MAD of its matched-pair ratios / sqrt(n)), which is
    what brings the false-change rate on ordinary stars to ~1-3 %.  Floor 1 %."""
    n = len(fc)
    lf = np.log(np.clip(bright, 1e-12, None))
    iso = np.nan_to_num(dom, nan=0.0) >= 0.5
    out = np.full(n, np.nan)
    for grp in (iso, ~iso):
        okall = np.where(grp & ordinary & np.isfinite(fc))[0]
        g = 1.4826 * np.median(np.abs(fc[okall] - np.median(fc[okall]))) if len(okall) >= 10 else 0.10
        ok = okall[np.isfinite(lf[okall])]
        order = ok[np.argsort(lf[ok])]; L = lf[order]
        for s in np.where(grp & np.isfinite(fc))[0]:
            v = None
            if np.isfinite(lf[s]):
                for w in (np.log(1.5), np.log(2.5), np.log(4)):
                    lo, hi = np.searchsorted(L, lf[s] - w), np.searchsorted(L, lf[s] + w)
                    if hi - lo >= 30:
                        v = fc[order[lo:hi]]; break
            out[s] = 1.4826 * np.median(np.abs(v - np.median(v))) if v is not None else g
    e = np.where(np.isfinite(rerr), rerr, 0.0)
    return np.where(np.isfinite(fc), np.maximum(0.01, np.sqrt(out ** 2 + e ** 2)), np.nan)


# ---------------------------------------------------------------- detection on matched co-adds
def matched_groups(ex, va, vb, ra0, dec0):
    groups = {va: [], vb: []}; nm = 0
    for d in range(1, 7):
        A = [e for e in ex if e["visit"] == va and e["det"] == d]; B = [e for e in ex if e["visit"] == vb and e["det"] == d]
        if not A or not B:
            continue
        la = np.array([e["lc"] for e in A]); lb = np.array([e["lc"] for e in B])
        dl = np.abs(la[:, None] - lb[None, :]); dl = np.where(np.isfinite(dl), dl, 9)
        usedA, usedB = set(), set()
        for flat in np.argsort(dl, axis=None):
            i, j = np.unravel_index(flat, dl.shape)
            if dl[i, j] >= TOL:
                break
            if i in usedA or j in usedB:
                continue
            usedA.add(i); usedB.add(j); band = f"SPHEREx-D{d}"; nm += 1      # one band per detector, as the pipeline groups
            groups[va].append(dict(path=A[i]["path"], band=band, mjd=A[i]["mjd"], obs_id=A[i]["obs"], index=nm, epoch=va))
            groups[vb].append(dict(path=B[j]["path"], band=band, mjd=B[j]["mjd"], obs_id=B[j]["obs"], index=nm, epoch=vb))
    return groups, nm


def detect_pair(field, groups, va, vb):
    stacks, noise_maps, excluded, n_bands, extras = harness.coadd(field, groups)
    psf = harness.psf_from_extras(extras, [va, vb], [x["path"] for x in groups[va] + groups[vb]], field["pixscale"])
    s1, s2 = harness.scalar_noise(noise_maps[va]), harness.scalar_noise(noise_maps[vb])
    if not (np.isfinite(s1) and np.isfinite(s2)):
        return None
    D, S = harness.subtract(stacks[va], stacks[vb], s1, s2, psf)
    dt = harness.dt_years(field, va, vb)
    dets = harness.detect(S, dt, None, field["pixscale"])
    for d in dets:
        d["epochs"] = (va, vb); d["pair"] = f"E{va}->E{vb}"
    ctx = harness.make_ctx(field, stacks, noise_maps, excluded, n_bands, va, vb, D, S, dets, psf, extras=extras)
    ctx["dt_years"] = dt
    return ctx


def feature_rows(ctx, va, vb):
    dets = ctx["detections"]
    a, b = ctx["stacks"][va], ctx["stacks"][vb]
    D, S = ctx["D"], ctx["S"]
    na, nb = harness.scalar_noise(ctx["noise_maps"][va]), harness.scalar_noise(ctx["noise_maps"][vb])
    sd = V.robust(D)
    stats = V.pair_stats(a, b, D, S, na, nb, sd)
    try:
        cmod = V.colour_model(ctx, a, b, va, vb)
    except Exception:
        cmod = None
    rows = []
    for d in dets:
        pos = harness.detection_position(d)
        if pos is None:
            continue
        try:
            f = extract_features(d, ctx)
        except Exception:
            continue
        X = np.array([float(f.get(k)) if f.get(k) is not None else np.nan for k in FEATURE_NAMES], np.float32)
        st = V.make_stamp(a, b, D, S, na, nb, sd, int(pos[0]), int(pos[1]))
        cf = np.array(V.ctx_row(st.astype(np.float32), stats), np.float32)
        try:
            co = np.array(V.col_row(pos, cmod, a, b), np.float32)
        except Exception:
            co = np.full(9, np.nan, np.float32)
        ra, dec = ctx["wcs"].pixel_to_world_values(float(pos[1]), float(pos[0]))
        rows.append(dict(X=X, stamp=st, CF=cf, COL=co, kind=KIND.get(d.get("kind"), 3), ra=float(ra), dec=float(dec),
                         snr=float(d.get("snr") or np.nan)))
    return rows


# ---------------------------------------------------------------- catalogues -> star list
def star_list(cat, field_ra, field_dec, half_deg):
    repo = cat.get("repo") or {}
    c0 = np.cos(np.radians(field_dec))
    inbox = lambda ra, dec: (np.abs(((ra - field_ra + 180) % 360 - 180) * c0) < half_deg) & (np.abs(dec - field_dec) < half_deg)
    G = [g for g in repo.get("gaia") or [] if g.get("gmag") is not None]
    gra = np.array([g["ra"] for g in G]); gde = np.array([g["dec"] for g in G]); gm = np.array([g["gmag"] for g in G])
    bp = np.array([g.get("bpmag") if g.get("bpmag") is not None else np.nan for g in G], float)
    rp = np.array([g.get("rpmag") if g.get("rpmag") is not None else np.nan for g in G], float)
    vflag = np.array([str(g.get("var_flag") or "").upper() == "VARIABLE" for g in G])
    ruwe = np.array([g.get("ruwe") if g.get("ruwe") is not None else np.nan for g in G], float)
    sid = np.array([str(g.get("source_id")) for g in G])
    tree = cKDTree(np.c_[gra * c0, gde]) if len(G) else None
    # dominance: share of Gaia G-flux inside 15" (box used by v16 COL ~ 15")
    gfl = 10 ** (-0.4 * (gm - 15))
    dom = np.zeros(len(G))
    if tree is not None:
        for j, nb in enumerate(tree.query_ball_point(np.c_[gra * c0, gde], 9.3 / 3600)):
            dom[j] = gfl[j] / gfl[nb].sum()
    # catalogue variables
    var_pos = []                                  # (ra, dec, provenance)
    gv = {str(r["source_id"]): r for r in cat.get("gvari") or []}
    seen = set(); vsx_rows = []
    for r in list(cat.get("vsx") or []) + list(repo.get("vsx") or []):     # mirror + repo query (mirror can drop rows)
        key = (str(r.get("name")).strip(), round(r.get("ra") or 0, 4))
        if key not in seen:
            seen.add(key); vsx_rows.append(r)
    for k, r in enumerate(vsx_rows):
        if r.get("ra") is not None:
            var_pos.append((r["ra"], r["dec"], "vsx", r.get("type"), (r.get("min") or np.nan) - (r.get("max") or np.nan) if r.get("min") and r.get("max") else np.nan))
    for r in cat.get("asassn") or []:
        if r.get("ra") is not None:
            var_pos.append((r["ra"], r["dec"], "asassn", r.get("type"), r.get("amp") if r.get("amp") is not None else np.nan))
    for r in cat.get("gvari") or []:
        if r.get("ra") is not None:
            var_pos.append((r["ra"], r["dec"], "gaia_cls", r.get("cls"), np.nan))
    for j in np.where(vflag)[0]:
        if sid[j] not in gv:
            var_pos.append((gra[j], gde[j], "gaia_flag", "VARIABLE", np.nan))
    wv = [(r["ra"], r["dec"]) for r in cat.get("wvar") or [] if r.get("var_flg") and str(r["var_flg"])[0].isdigit() and int(str(r["var_flg"])[0]) >= 7]
    wtree = cKDTree(np.c_[np.array([w[0] for w in wv]) * c0, [w[1] for w in wv]]) if wv else None
    # star list: Gaia G<18.5 in the box + catalogue variables without a Gaia counterpart
    box = inbox(gra, gde) if len(G) else np.zeros(0, bool)
    glim = 19.5
    if box.sum() > 6000:
        glim = min(19.5, float(np.sort(gm[box])[5999]))
    sel = np.where((gm < glim) & box)[0] if len(G) else np.zeros(0, int)
    stars = dict(ra=list(gra[sel]), dec=list(gde[sel]), gmag=list(gm[sel]), bprp=list((bp - rp)[sel]), dom=list(dom[sel]),
                 ruwe=list(ruwe[sel]), gidx=list(sel), prov=[set() for _ in sel], vtype=["" for _ in sel], vamp=[np.nan] * len(sel))
    spos = cKDTree(np.c_[np.array(stars["ra"]) * c0, stars["dec"]]) if len(sel) else None
    for ra, dec, prov, typ, amp in var_pos:
        if not inbox(np.array([ra]), np.array([dec]))[0]:
            continue
        hit = None
        if spos is not None:
            dd, jj = spos.query([ra * c0, dec], distance_upper_bound=(3.0 if prov.startswith("gaia") else 5.0) / 3600)
            if np.isfinite(dd):
                hit = jj
        if hit is None:                          # own entry (VSX/ASAS-SN star fainter than G 18.5 or no Gaia)
            stars["ra"].append(ra); stars["dec"].append(dec); stars["gmag"].append(np.nan); stars["bprp"].append(np.nan)
            stars["dom"].append(np.nan); stars["ruwe"].append(np.nan); stars["gidx"].append(-1); stars["prov"].append(set())
            stars["vtype"].append(""); stars["vamp"].append(np.nan)
            hit = len(stars["ra"]) - 1
            spos = cKDTree(np.c_[np.array(stars["ra"]) * c0, stars["dec"]])
        stars["prov"][hit].add(prov)
        if typ and not stars["vtype"][hit]:
            stars["vtype"][hit] = str(typ)
        if np.isfinite(amp) and not np.isfinite(stars["vamp"][hit]):
            stars["vamp"][hit] = float(amp)
    if wtree is not None:
        for s in range(len(stars["ra"])):
            if np.isfinite(wtree.query([stars["ra"][s] * c0, stars["dec"][s]], distance_upper_bound=3 / 3600)[0]):
                stars["prov"][s].add("wise_ir")
    for k in ("ra", "dec", "gmag", "bprp", "dom", "ruwe", "vamp"):
        stars[k] = np.array(stars[k], float)
    stars["gidx"] = np.array(stars["gidx"])
    # near any catalogue variable (10") -> not usable as ordinary
    vp = np.array([(r, d) for r, d, *_ in var_pos]) if var_pos else np.zeros((0, 2))
    near = np.zeros(len(stars["ra"]), bool)
    if len(vp):
        vt = cKDTree(np.c_[vp[:, 0] * c0, vp[:, 1]])
        near = np.isfinite(vt.query(np.c_[stars["ra"] * c0, stars["dec"]], distance_upper_bound=10 / 3600)[0])
    stars["near_var"] = near
    stars["is_var"] = np.array([bool(p - {"wise_ir"}) for p in stars["prov"]])
    stars["glim"] = glim if len(G) else None
    return stars


# ---------------------------------------------------------------- main
def run(patch):
    t0 = time.time()
    log = dict(patch=patch, pairs=[], funnel={})
    J, ex = load_meta(patch)
    ra0, dec0 = J["ra"], J["dec"]
    nvis = 1 + max(e["visit"] for e in ex)
    log["n_exposures"], log["n_visits"] = len(ex), nvis
    # centre wavelength for detection matching
    for e in ex:
        try:
            with fits.open(e["path"]) as h:
                w = WCS(h["IMAGE"].header)
            e["lc"] = float(lnlam_at(e, w, [ra0], [dec0])[0][0])
        except Exception:
            e["lc"] = np.nan
    cat = json.load(open(os.path.join(HERE, "catalogs", f"{patch}.json")))
    stars = star_list(cat, ra0, dec0, half_deg=0.075)
    ns = len(stars["ra"])
    log["n_stars"], log["n_catvar"], log["gaia_limit"] = ns, int(stars["is_var"].sum()), stars.get("glim")
    F, E, L = photometry(ex, stars["ra"], stars["dec"])
    c0 = np.cos(np.radians(dec0))
    dx = (((stars["ra"] - ra0 + 180) % 360) - 180) * c0 * 60; dy = (stars["dec"] - dec0) * 60
    field = dict(target=patch, meta={"meta": {"ra": ra0, "dec": dec0}}, ra=ra0, dec=dec0, npix=int(config.NPIX),
                 pixscale=float(config.PIXSCALE_ARCSEC), wcs=make_target_wcs(ra0, dec0, npix=int(config.NPIX)),
                 catalogs=cat.get("repo") or {}, exposures=[],
                 epoch_mjd={v: float(np.mean([e["mjd"] for e in ex if e["visit"] == v])) for v in range(nvis)})
    vidx = {v: [k for k, e in enumerate(ex) if e["visit"] == v] for v in range(nvis)}
    pair_fc = {}
    out = {k: [] for k in ("X", "stamps", "y", "kind", "src", "inj_snr", "extra", "CF", "COL", "ra", "dec", "label4", "weight",
                           "provenance", "fc_A", "fc_B", "fc_all", "sig", "sig_B", "sig_all", "n_A", "n_B", "n_visits", "chi2_const", "pair",
                           "dominance", "gmag", "bprp", "vtype", "vamp", "star_id", "sep_arcsec", "zp_n", "scatter")}
    meas = {}
    for va in range(nvis):
        for vb in range(va + 1, nvis):
            P = dict(pair=f"{va}-{vb}")
            ia, ib = vidx[va], vidx[vb]
            if min(len(ia), len(ib)) < MIN_VISIT:
                P["dropped"] = f"tiny visit ({len(ia)}/{len(ib)} exposures)"; log["pairs"].append(P); continue
            res = pair_ratio(F, E, L, ex, ia, ib)
            lr = np.log(res["all"][0])
            # ordinary ensemble: local (whole 9' patch), Gaia G<18, dominant, not near a catalogued variable
            fA = np.nanmedian(F[:, ia], 1); eA = np.nanmedian(E[:, ia], 1)
            ens = (~stars["near_var"]) & (stars["gmag"] < 18) & (stars["dom"] >= 0.5) & (res["all"][1] >= 3) & (fA / eA > 20)
            ens &= ~(stars["ruwe"] > 1.4)
            model, zn = zp_model(lr, stars["bprp"], dx, dy, ens); P["zp_mode"] = "colour+plane"
            if model is None:                      # relax: fainter, less dominant, lower S/N
                ens = (~stars["near_var"]) & (stars["gmag"] < 19.5) & (stars["dom"] >= 0.3) & (res["all"][1] >= 2) & (fA / eA > 5)
                model, zn = zp_model(lr, stars["bprp"], dx, dy, ens); P["zp_mode"] = "relaxed"
            if model is None:                      # sparse field: constant zero point from >=5 stars, else 1.0
                m5 = ens & np.isfinite(lr)
                zc = float(np.median(lr[m5])) if m5.sum() >= 5 else 0.0
                model = (lambda b, x, y, zc=zc: np.full(len(x), zc)); zn = int(m5.sum())
                P["zp_mode"] = "median" if m5.sum() >= 5 else "unity (matched-wavelength zp = 1.00 +- 0.01 in v16)"
            P["ensemble"] = zn
            pred = model(stars["bprp"], dx, dy)
            fc = {t: np.exp(np.log(res[t][0]) - pred) - 1 for t in ("A", "B", "all")}
            # noise: all ordinary stars of similar brightness + the star's own ratio error, per half
            ordinary = (~stars["near_var"]) & (~stars["is_var"]) & (res["all"][1] >= 2)
            # bin noise by the star's OWN brightness (Gaia G as a flux), not by the crowded box flux
            gflux = np.where(np.isfinite(stars["gmag"]), 10 ** (-0.4 * (stars["gmag"] - 15)), np.nan)
            sc = {t: noise_model(fc[t], res[t][2], gflux, ordinary & (fA / eA > 3), stars["dom"]) for t in ("A", "B", "all")}
            ef = np.where(ens)[0]
            meas[(va, vb)] = (fc, sc, res)
            P["scatter_med"] = float(np.nanmedian(sc["all"][ef])) if len(ef) else None
            # detection on matched co-adds
            groups, nm = matched_groups(ex, va, vb, ra0, dec0)
            P["matched_exposure_pairs"] = nm
            if nm < 3:
                P["dropped"] = "few matched exposures"; log["pairs"].append(P); continue
            try:
                ctx = detect_pair(field, groups, va, vb)
            except Exception as exc:
                P["dropped"] = f"detect failed {exc}"; log["pairs"].append(P); continue
            if ctx is None:
                P["dropped"] = "no noise"; log["pairs"].append(P); continue
            rows = feature_rows(ctx, va, vb)
            P["detections"] = len(rows)
            log["pairs"].append(P)
            pair_fc[(va, vb)] = rows
    # constancy across all visit pairs (E1): mean sig^2 over pairs (pooled measurement)
    chi2 = np.full(ns, np.nan)
    if meas:
        S2 = np.array([(m[0]["all"] / m[1]["all"]) ** 2 for m in meas.values()])
        with np.errstate(all="ignore"):
            chi2 = np.nanmean(S2, 0)
    # ---------------- label each detection
    st_tree = cKDTree(np.c_[stars["ra"] * c0, stars["dec"]]) if ns else None
    fun = dict(detections=0, no_star=0, few_matches=0, catvar=0, ordinary=0, changed_real=0, steady=0, catalogued_quiet=0,
               grey_zone=0, uncatalogued_change=0, blended=0)
    for (va, vb), rows in pair_fc.items():
        fc, sc, res = meas[(va, vb)]
        for r in rows:
            fun["detections"] += 1
            lab, src, w, prov, s = "none", SRC["unl"], 0.0, "", -1
            sep = np.nan
            if st_tree is not None:
                cand = st_tree.query_ball_point([r["ra"] * c0, r["dec"]], 6.0 / 3600)
                if cand:
                    cand = np.array(cand)
                    seps = np.hypot((stars["ra"][cand] - r["ra"]) * c0, stars["dec"][cand] - r["dec"]) * 3600
                    isv = stars["is_var"][cand]
                    # prefer a catalogued variable within 6", else the brightest Gaia star within 4"
                    if isv.any():
                        k = cand[isv][np.argmin(seps[isv])]
                    else:
                        c4 = cand[seps <= 4.0]
                        k = c4[np.nanargmin(np.where(np.isfinite(stars["gmag"][c4]), stars["gmag"][c4], 99))] if len(c4) else -1
                    s = int(k)
                    if s >= 0:
                        sep = float(np.hypot((stars["ra"][s] - r["ra"]) * c0, stars["dec"][s] - r["dec"]) * 3600)
            if s < 0:
                fun["no_star"] += 1
            else:
                f_a, f_b, f_all = fc["A"][s], fc["B"][s], fc["all"][s]
                sg_a = f_a / sc["A"][s] if np.isfinite(sc["A"][s]) else np.nan
                nA, nB = res["A"][1][s], res["B"][1][s]
                prov = ",".join(sorted(stars["prov"][s]))
                if nA < 2 or not np.isfinite(f_a):
                    fun["few_matches"] += 1
                elif stars["is_var"][s]:
                    fun["catvar"] += 1
                    pv = stars["prov"][s]
                    src = SRC["vsx"] if "vsx" in pv else SRC["gaia"] if ("gaia_cls" in pv or "gaia_flag" in pv) else SRC["asassn"]
                    if abs(f_a) >= 0.10 and abs(sg_a) >= 3:
                        lab = "changed_real"
                        w = float(np.clip(min(1, (abs(sg_a) - 2) / 3) * min(1, (abs(f_a) - 0.08) / 0.07), 0.1, 1))
                    elif abs(f_a) + 2 * sc["A"][s] < 0.10:          # confidently below the change threshold
                        lab = "catalogued_quiet"; w = 0.0
                    else:
                        lab = "grey_zone"
                elif not stars["near_var"][s]:
                    fun["ordinary"] += 1
                    multi_ok = not (nvis >= 3 and np.isfinite(chi2[s]) and chi2[s] > 9)
                    if abs(f_a) < 0.03 and abs(f_a) + 2 * sc["A"][s] < 0.10 and multi_ok:   # steady AND measured well enough
                        lab, src = "steady", SRC["steady"]
                        w = float(np.clip((0.10 - abs(f_a) - 2 * sc["A"][s]) / 0.05, 0.1, 1))
                    elif abs(f_a) >= 0.10 and abs(sg_a) >= 3:
                        lab = "grey_zone"; prov = "uncatalogued_change"; fun["uncatalogued_change"] += 1
                    else:
                        lab = "grey_zone"
                if lab in fun:
                    fun[lab] += 1
                if np.isfinite(stars["dom"][s]) and stars["dom"][s] < 0.5 and lab in ("changed_real", "steady"):
                    fun["blended"] += 1
            y = 1 if lab == "changed_real" else 0 if lab == "steady" else -1
            for k, v in (("X", r["X"]), ("stamps", r["stamp"]), ("CF", r["CF"]), ("COL", r["COL"]), ("kind", r["kind"]), ("ra", r["ra"]),
                         ("dec", r["dec"]), ("label4", lab), ("weight", w), ("provenance", prov), ("y", y), ("src", src),
                         ("inj_snr", np.nan), ("pair", f"{va}-{vb}"), ("n_visits", nvis), ("sep_arcsec", sep)):
                out[k].append(v)
            if s >= 0:
                vals = dict(extra=fc["A"][s], fc_A=fc["A"][s], fc_B=fc["B"][s], fc_all=fc["all"][s],
                            sig=fc["A"][s] / sc["A"][s], sig_B=fc["B"][s] / sc["B"][s], sig_all=fc["all"][s] / sc["all"][s],
                            n_A=res["A"][1][s], n_B=res["B"][1][s],
                            chi2_const=chi2[s], dominance=stars["dom"][s], gmag=stars["gmag"][s], bprp=stars["bprp"][s],
                            vtype=stars["vtype"][s], vamp=stars["vamp"][s], star_id=s, zp_n=next((p["ensemble"] for p in log["pairs"] if p["pair"] == f"{va}-{vb}"), 0),
                            scatter=sc["A"][s])
            else:
                vals = dict(extra=np.nan, fc_A=np.nan, fc_B=np.nan, fc_all=np.nan, sig=np.nan, sig_B=np.nan, sig_all=np.nan, n_A=0, n_B=0, chi2_const=np.nan,
                            dominance=np.nan, gmag=np.nan, bprp=np.nan, vtype="", vamp=np.nan, star_id=-1, zp_n=0, scatter=np.nan)
            for k, v in vals.items():
                out[k].append(v)
    log["funnel"] = fun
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
    np.savez_compressed(os.path.join(HERE, "startables", f"{patch}.npz"), **{c: np.array([t[k] for t in T], dtype=(str if c in ("pair", "prov", "vtype") else float)) for k, c in enumerate(cols)} if T else {})
    if out["X"]:
        arr = {}
        for k, v in out.items():
            if k == "stamps":
                arr[k] = np.stack(v).astype(np.float16)
            elif k in ("X", "CF", "COL"):
                arr[k] = np.stack(v).astype(np.float32)
            elif k in ("label4", "provenance", "pair", "vtype"):
                arr[k] = np.array(v, dtype=str)
            elif k in ("y", "kind", "src"):
                arr[k] = np.array(v, np.int8)
            else:
                arr[k] = np.array(v, np.float32)
        np.savez_compressed(os.path.join(OUT, f"{patch}.npz"), **arr)
    log["seconds"] = round(time.time() - t0)
    json.dump(log, open(os.path.join(LOG, f"{patch}.json"), "w"), indent=1, default=str)
    return log


if __name__ == "__main__":
    for p in sys.argv[1:]:
        try:
            L = run(p)
            print(p, L["n_visits"], L["funnel"], L["seconds"], "s", flush=True)
        except Exception:
            print(p, "FAILED", traceback.format_exc(), flush=True)
