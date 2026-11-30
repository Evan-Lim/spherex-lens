"""build21 = track4/scripts/build4.py with the v19 train21 folders (cache/, catalogs/, realexam21/).
realexam8 builder for ONE patch (Track 4 of v18).  Re-uses Track 2's build_patch.py (imported, unchanged) for the
photometry, wavelength-matched pair ratios, local zero point, noise model, matched co-adds, ZOGY detection and the
v16 feature blocks.  Changes against realexam7 (all documented in SUMMARY.md):
  * exposures = DR1 fullcache + new QR3 cut-outs (track4/cache/<patch>/rows.json);
  * visits = exposures grouped by >20 d gaps (as Track 2); a visit spanning >40 d (continuous coverage near the
    ecliptic poles: LMC/SMC) is cut into 30-day windows; ALL visit pairs with >=15 exposures each are used;
  * OGLE (track6 parse of the OCVS) adds catalogued variables (provenance 'ogle');
  * phase-targeted pairs (A2): for OGLE pulsators/eclipsing binaries with an ephemeris, the exposure pairs matched at
    the star's own wavelength are filtered to those with a large predicted brightness difference (one sign); the
    measurement (pair ratios, local zero point, noise model) and a co-add + ZOGY detection are run on just those
    exposures; rows from these runs are kept only for detections assigned to the target star (pair='va-vb:ph');
  * new keys: mode ('coadd'), detector (D1..D6, see det_of_row), star_uid (global star id), vclass (L3), ptarget,
    pred_dI (predicted IR magnitude difference for phase-targeted rows), t_A, t_B (mean MJD of the two exposure sets).
    python build4.py <patch> [--nophase] [--sigma S]   -> realexam8/<patch>.npz, logs/<patch>.json, startables/<patch>.npz
"""
import csv, glob, json, os, sys, time, traceback, warnings
import numpy as np

warnings.filterwarnings("ignore")
SCR = r"C:/Users/User/spherex-ml/v18/track4/scripts"            # build21: Track 4 code, v19 train21 folders
T4 = os.path.dirname(SCR)
T21 = os.path.dirname(os.path.abspath(__file__))
ROOT = r"C:/Users/User/spherex-ml"   # spherex-ml root (track4 now lives in v18/)
T2 = os.path.join(ROOT, "v17", "track2")
sys.path.insert(0, T2)
sys.path.insert(0, SCR)
import build_patch as B                       # chdir(repo_v16), imports harness / features
from astropy.io import fits
from astropy.wcs import WCS
from scipy.spatial import cKDTree
import config
from step2_coadd import make_target_wcs
from spherexlens.eval import harness
import vclass as VC

FULL = B.FULL
CACHE = os.path.join(T21, "cache")
SIGMA = None
for i, a in enumerate(sys.argv):
    if a == "--sigma":
        SIGMA = float(sys.argv[i + 1])
VARIANT = "" if SIGMA is None else f"_sig{SIGMA:g}"
OUT = os.path.join(T21, "realexam21" + VARIANT); LOG = os.path.join(T21, "logs", "build" + VARIANT)
STT = os.path.join(T21, "startables21" + VARIANT)
for d in (OUT, LOG, STT):
    os.makedirs(d, exist_ok=True)
TOL, MIN_VISIT, GAP_D = B.TOL, B.MIN_VISIT, B.GAP_D
MAXSPAN, WIN = 40.0, 30.0
KIND, SRC = B.KIND, dict(B.SRC, ogle=29)
OGLE_STARS = os.path.join(ROOT, "v18", "track6", "ogle", "ogle_in_patches_stars.csv")
OGLE_EXTRA = os.path.join(T4, "ogle", "ogle_extra_stars.csv")       # bulge ECL parsed by track4 (if track6 lacks them)
IRSCALE = {"pulsator": 0.35, "eclipsing": 1.0}                        # SPHEREx (1-5 um) / I-band amplitude
PH_MIN_DMAG = 0.10                                                    # predicted |dm| (IR mag) for a phase-selected pair
PH_MIN_PAIRS = 4
PH_MAX_PAIRS = 40
PH_MAX_I = 18.0


# ---------------------------------------------------------------- exposures + visits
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


def load_meta(patch):
    p = os.path.join(CACHE, patch, "rows.json")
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
    # gap visits (Track 2 rule)
    g, last = -1, None
    for e in ex:
        if last is None or e["mjd"] - last > GAP_D:
            g += 1
        e["gvisit"] = g; last = e["mjd"]
    # long visits -> 30-day windows; windows with < MIN_VISIT exposures merge into the previous one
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
        if size < MIN_VISIT and cur > 0:              # small tail joins the previous window
            for i in grp:
                if grp[i] == cur:
                    grp[i] = cur - 1
            cur -= 1
        for e, wi in zip(E, w):
            e["visit"] = v + 1 + grp[wi]
        v += cur + 1
    return J, ex


# ---------------------------------------------------------------- OGLE ephemerides
def load_ogle(patch):
    rows = []
    for f in (OGLE_STARS, OGLE_EXTRA):
        if os.path.exists(f):
            for r in csv.DictReader(open(f)):
                if r.get("patch") == patch:
                    rows.append(r)
    seen, out = set(), []
    for r in rows:
        if r["ident"] in seen:
            continue
        seen.add(r["ident"]); out.append(r)
    return out


def fnum(x):
    try:
        v = float(x)
        return v if np.isfinite(v) else np.nan
    except Exception:
        return np.nan


def lc_model(r, mjd):
    """Predicted I-band magnitude offset (mag, + = fainter) at MJD for an OGLE star; None if no usable ephemeris.
    OGLE epochs are HJD-2450000 (max light for pulsators, primary minimum for eclipsing); HJD-MJD offset 2400000.5
    -> MJD = epoch + 49999.5 (heliocentric correction <= 0.006 d, ignored)."""
    P, T0 = fnum(r.get("period")), fnum(r.get("epoch"))
    if not (np.isfinite(P) and np.isfinite(T0) and P > 0):
        return None
    cls = r.get("unified_class")
    ph = ((np.asarray(mjd) - (T0 + 49999.5)) / P) % 1.0
    typ = str(r.get("ogle_type") or "")
    if cls == "pulsator":
        A = fnum(r.get("I_amp"))
        if not np.isfinite(A):
            return None
        if typ.startswith(("RRab", "DCEP_F", "BLHer", "WVir", "ACEP_F")):          # sawtooth: max at 0, slow decline, fast rise
            rise = 0.15 if typ.startswith("RRab") else 0.3
            m = np.where(ph < 1 - rise, ph / (1 - rise), (1 - ph) / rise)             # 0 at max .. 1 at min
            return A * (m - 0.5)
        return -0.5 * A * np.cos(2 * np.pi * ph)                                     # near-sinusoidal (RRc, 1O Cep, DSCT)
    if cls == "eclipsing":
        d1, d2 = fnum(r.get("depth1")), fnum(r.get("depth2"))
        if not np.isfinite(d1):
            return None
        d2 = d2 if np.isfinite(d2) else 0.0
        if typ in ("ELL", "ECL-C") or P < 1.0:                                        # contact / ellipsoidal: continuous
            prim = (ph < 0.25) | (ph > 0.75)
            return np.where(prim, d1, d2) * 0.5 * (1 + np.cos(4 * np.pi * ph))
        w = 0.04                                                                      # detached: Gaussian eclipses, width ~0.04 phase
        dp1 = np.minimum(ph, 1 - ph); dp2 = np.abs(ph - 0.5)
        return d1 * np.exp(-0.5 * (dp1 / w) ** 2) + d2 * np.exp(-0.5 * (dp2 / w) ** 2)
    return None


def phase_sigma(r, mjd):
    P, T0, eP = fnum(r.get("period")), fnum(r.get("epoch")), fnum(r.get("period_err"))
    if not np.isfinite(eP):
        eP = 1e-6 * P if np.isfinite(P) else np.nan
    return abs(mjd - (T0 + 49999.5)) / P * eP / P


# ---------------------------------------------------------------- catalogues -> star list (Track 2 + OGLE)
def star_list(cat, field_ra, field_dec, half_deg, ogle):
    cat = dict(cat)
    # OGLE stars enter as catalogued variables; ephemerides kept per star
    cat["ogle"] = ogle
    stars = _star_list(cat, field_ra, field_dec, half_deg)
    return stars


def _star_list(cat, field_ra, field_dec, half_deg):
    """B.star_list (unchanged) + OGLE stars: matched to the star list within 3" (else a new entry, as B does for
    VSX stars without Gaia), provenance 'ogle', vtype 'OGLE:<type>' when no other type, near_var recomputed."""
    repo = cat.get("repo") or {}
    st = B.star_list(cat, field_ra, field_dec, half_deg)
    n0 = len(st["ra"]); c0 = np.cos(np.radians(field_dec))
    inbox = lambda ra, dec: abs(((ra - field_ra + 180) % 360 - 180) * c0) < half_deg and abs(dec - field_dec) < half_deg
    L_ = {k: list(st[k]) for k in ("ra", "dec", "gmag", "bprp", "dom", "ruwe", "gidx", "vamp")}
    prov = st["prov"]; vtype = st["vtype"]; orow = [None] * n0
    tree = cKDTree(np.c_[st["ra"] * c0, st["dec"]]) if n0 else None
    opos = []
    for r in cat.get("ogle") or []:
        ra, dec = fnum(r.get("ra")), fnum(r.get("dec"))
        if not (np.isfinite(ra) and inbox(ra, dec)):
            continue
        opos.append((ra, dec))
        hit = None
        if tree is not None:
            dd, j = tree.query([ra * c0, dec], distance_upper_bound=3.0 / 3600)
            if np.isfinite(dd):
                hit = int(j)
        if hit is None:
            for k, v in (("ra", ra), ("dec", dec), ("gmag", np.nan), ("bprp", np.nan), ("dom", np.nan), ("ruwe", np.nan), ("gidx", -1), ("vamp", np.nan)):
                L_[k].append(v)
            prov.append(set()); vtype.append(""); orow.append(None); hit = len(L_["ra"]) - 1
        prov[hit].add("ogle")
        if orow[hit] is None:
            orow[hit] = r
        if not vtype[hit]:
            vtype[hit] = "OGLE:" + str(r.get("ogle_type"))
        if not np.isfinite(L_["vamp"][hit]):
            L_["vamp"][hit] = fnum(r.get("I_amp")) if np.isfinite(fnum(r.get("I_amp"))) else fnum(r.get("depth1"))
    for k in ("ra", "dec", "gmag", "bprp", "dom", "ruwe", "vamp"):
        st[k] = np.array(L_[k], float)
    st["gidx"] = np.array(L_["gidx"]); st["prov"] = prov; st["vtype"] = vtype; st["ogle_row"] = orow
    n = len(st["ra"])
    near = np.concatenate([st["near_var"], np.zeros(n - n0, bool)])
    if opos:
        ot = cKDTree(np.c_[np.array(opos)[:, 0] * c0, np.array(opos)[:, 1]])
        near |= np.isfinite(ot.query(np.c_[st["ra"] * c0, st["dec"]], distance_upper_bound=10 / 3600)[0])
    st["near_var"] = near
    st["is_var"] = np.array([bool(p - {"wise_ir"}) for p in st["prov"]])
    # global star id (C4)
    G = [g for g in repo.get("gaia") or [] if g.get("gmag") is not None]
    sid = [str(g.get("source_id")) for g in G]
    uid = []
    for k in range(n):
        gi = int(st["gidx"][k])
        if gi >= 0:
            uid.append("gaiadr3:" + sid[gi])
        elif st["ogle_row"][k] is not None:
            uid.append("ogle:" + st["ogle_row"][k]["ident"])
        else:
            uid.append(f"pos:{st['ra'][k]:.5f}{st['dec'][k]:+.5f}")
    st["uid"] = np.array(uid)
    st["vclass"] = np.array([_vclass(st, k) for k in range(n)])
    return st


def _vclass(st, k):
    if not st["is_var"][k]:
        return "none"
    o = st["ogle_row"][k]
    if o is not None and o.get("unified_class") in VC.CLASSES:
        return o["unified_class"]
    t = str(st["vtype"][k])
    if t.startswith("OGLE:"):
        return VC.vclass(t[5:])
    return VC.vclass(t)


# ---------------------------------------------------------------- per-detector numbers at a position
def det_numbers(F, E, L, ex, ia, ib, rows):
    """For positions `rows` (indices into F): per detector median matched-pair ln ratio and its error.
    Returns arrays [len(rows), 6] (lnr, err, npairs)."""
    out_l = np.full((len(rows), 6), np.nan); out_e = np.full((len(rows), 6), np.nan); out_n = np.zeros((len(rows), 6), int)
    for d in range(1, 7):
        A = [k for k in ia if ex[k]["det"] == d]; Bv = [k for k in ib if ex[k]["det"] == d]
        if not A or not Bv:
            continue
        LA, LB = L[rows][:, A], L[rows][:, Bv]
        dl = np.abs(LA[:, :, None] - LB[:, None, :]); dl = np.where(np.isfinite(dl), dl, 9)
        jb = dl.argmin(2); best = np.take_along_axis(dl, jb[:, :, None], 2)[:, :, 0]
        fa = F[rows][:, A]; fb = np.take_along_axis(F[rows][:, Bv], jb, 1)
        ok = (best < TOL) & np.isfinite(fa) & np.isfinite(fb) & (fa > 0) & (fb > 0)
        for i in range(len(rows)):
            v = np.log(fb[i][ok[i]] / fa[i][ok[i]])
            out_n[i, d - 1] = len(v)
            if len(v):
                out_l[i, d - 1] = np.median(v)
                out_e[i, d - 1] = 1.2533 * 1.4826 * np.median(np.abs(v - np.median(v))) / np.sqrt(len(v)) if len(v) >= 3 else np.nan
    return out_l, out_e, out_n


def pick_detector(lnr, err, npr, zp=0.0):
    """D1..D6: the detector whose matched-pair change (after the pair's zero point) is most significant
    (>=3 pairs); else the detector with the most matched pairs; '' if none."""
    sig = np.abs(lnr - zp) / np.maximum(np.nan_to_num(err, nan=np.inf), 0.01)
    sig = np.where(npr >= 3, sig, -1)
    if np.nanmax(sig) > 0:
        return f"D{int(np.nanargmax(sig)) + 1}"
    if npr.max() > 0:
        return f"D{int(np.argmax(npr)) + 1}"
    return ""


# ---------------------------------------------------------------- measurement for an exposure subset
def measure(F, E, L, ex, stars, ia, ib, dx, dy, P):
    res = B.pair_ratio(F, E, L, ex, ia, ib)
    lr = np.log(res["all"][0])
    fA = np.nanmedian(F[:, ia], 1); eA = np.nanmedian(E[:, ia], 1)
    ens = (~stars["near_var"]) & (stars["gmag"] < 18) & (stars["dom"] >= 0.5) & (res["all"][1] >= 3) & (fA / eA > 20)
    ens &= ~(stars["ruwe"] > 1.4)
    model, zn = B.zp_model(lr, stars["bprp"], dx, dy, ens); P["zp_mode"] = "colour+plane"
    if model is None:
        ens = (~stars["near_var"]) & (stars["gmag"] < 19.5) & (stars["dom"] >= 0.3) & (res["all"][1] >= 2) & (fA / eA > 5)
        model, zn = B.zp_model(lr, stars["bprp"], dx, dy, ens); P["zp_mode"] = "relaxed"
    if model is None:
        m5 = ens & np.isfinite(lr)
        zc = float(np.median(lr[m5])) if m5.sum() >= 5 else 0.0
        model = (lambda b, x, y, zc=zc: np.full(len(x), zc)); zn = int(m5.sum())
        P["zp_mode"] = "median" if m5.sum() >= 5 else "unity (matched-wavelength zp = 1.00 +- 0.01 in v16)"
    P["ensemble"] = zn
    pred = model(stars["bprp"], dx, dy)
    fc = {t: np.exp(np.log(res[t][0]) - pred) - 1 for t in ("A", "B", "all")}
    ordinary = (~stars["near_var"]) & (~stars["is_var"]) & (res["all"][1] >= 2)
    gflux = np.where(np.isfinite(stars["gmag"]), 10 ** (-0.4 * (stars["gmag"] - 15)), np.nan)
    sc = {t: B.noise_model(fc[t], res[t][2], gflux, ordinary & (fA / eA > 3), stars["dom"]) for t in ("A", "B", "all")}
    ef = np.where(ens)[0]
    P["scatter_med"] = float(np.nanmedian(sc["all"][ef])) if len(ef) else None
    return fc, sc, res, pred


def detect_groups(field, groups, va, vb, sigma=None):
    if sigma is None:
        return B.detect_pair(field, groups, va, vb)
    stacks, noise_maps, excluded, n_bands, extras = harness.coadd(field, groups)
    psf = harness.psf_from_extras(extras, [va, vb], [x["path"] for x in groups[va] + groups[vb]], field["pixscale"])
    s1, s2 = harness.scalar_noise(noise_maps[va]), harness.scalar_noise(noise_maps[vb])
    if not (np.isfinite(s1) and np.isfinite(s2)):
        return None
    D, S = harness.subtract(stacks[va], stacks[vb], s1, s2, psf)
    dt = harness.dt_years(field, va, vb)
    dets = harness.detect(S, dt, sigma, field["pixscale"])
    for d in dets:
        d["epochs"] = (va, vb); d["pair"] = f"E{va}->E{vb}"
    ctx = harness.make_ctx(field, stacks, noise_maps, excluded, n_bands, va, vb, D, S, dets, psf, extras=extras)
    ctx["dt_years"] = dt
    return ctx


def s_at(ctx, ra, dec):
    """max |S| (ZOGY significance) within 2 grid px (6") of each position, and masked flag; NaN outside."""
    S = ctx["S"]; w = ctx["wcs"]
    x, y = w.world_to_pixel_values(np.asarray(ra, float), np.asarray(dec, float))
    out = np.full(len(x), np.nan); sgn = np.zeros(len(x))
    for i, (xx, yy) in enumerate(zip(x, y)):
        xi, yi = int(round(xx)), int(round(yy))
        if 2 <= xi < S.shape[1] - 2 and 2 <= yi < S.shape[0] - 2:
            box = S[yi - 2:yi + 3, xi - 2:xi + 3]
            if np.isfinite(box).any():
                j = np.nanargmax(np.abs(box)); out[i] = np.abs(box).flat[j]; sgn[i] = np.sign(box.flat[j])
    return out, sgn


# ---------------------------------------------------------------- main
def run(patch, phase=True):
    t0 = time.time()
    log = dict(patch=patch, pairs=[], phase_pairs=[], funnel={}, sigma=SIGMA or float(config.DETECTION_SIGMA))
    J, ex = load_meta(patch)
    ra0, dec0 = J["ra"], J["dec"]
    nvis = 1 + max(e["visit"] for e in ex)
    log["n_exposures"], log["n_visits"] = len(ex), nvis
    log["n_new_exposures"] = sum(1 for e in ex if e["coll"] == "spherex_qr3")
    log["visits"] = [dict(v=v, n=sum(1 for e in ex if e["visit"] == v), mjd0=min(e["mjd"] for e in ex if e["visit"] == v),
                          mjd1=max(e["mjd"] for e in ex if e["visit"] == v), gvisit=ex[[e["visit"] for e in ex].index(v)]["gvisit"])
                     for v in range(nvis)]
    for e in ex:
        try:
            with fits.open(e["path"]) as h:
                w = WCS(h["IMAGE"].header)
            e["lc"] = float(B.lnlam_at(e, w, [ra0], [dec0])[0][0])
        except Exception:
            e["lc"] = np.nan
    cat = json.load(open(os.path.join(T21, "catalogs", f"{patch}.json")))
    ogle = load_ogle(patch)
    stars = star_list(cat, ra0, dec0, 0.075, ogle)
    ns = len(stars["ra"])
    log["n_stars"], log["n_catvar"], log["gaia_limit"], log["n_ogle"] = ns, int(stars["is_var"].sum()), stars.get("glim"), \
        int(sum(o is not None for o in stars["ogle_row"]))
    F, E, L = B.photometry(ex, stars["ra"], stars["dec"])
    log["t_phot"] = round(time.time() - t0)
    c0 = np.cos(np.radians(dec0))
    dx = (((stars["ra"] - ra0 + 180) % 360) - 180) * c0 * 60; dy = (stars["dec"] - dec0) * 60
    field = dict(target=patch, meta={"meta": {"ra": ra0, "dec": dec0}}, ra=ra0, dec=dec0, npix=int(config.NPIX),
                 pixscale=float(config.PIXSCALE_ARCSEC), wcs=make_target_wcs(ra0, dec0, npix=int(config.NPIX)),
                 catalogs=cat.get("repo") or {}, exposures=[],
                 epoch_mjd={v: float(np.mean([e["mjd"] for e in ex if e["visit"] == v])) for v in range(nvis)})
    vidx = {v: [k for k, e in enumerate(ex) if e["visit"] == v] for v in range(nvis)}
    runs = {}            # key -> dict(rows, fc, sc, res, ia, ib, va, vb, pred, mode, target, pred_dI, Sat)
    cv = np.where(stars["is_var"])[0]
    for va in range(nvis):
        for vb in range(va + 1, nvis):
            key = f"{va}-{vb}"; P = dict(pair=key)
            ia, ib = vidx[va], vidx[vb]
            if min(len(ia), len(ib)) < MIN_VISIT:
                P["dropped"] = f"tiny visit ({len(ia)}/{len(ib)} exposures)"; log["pairs"].append(P); continue
            fc, sc, res, pred = measure(F, E, L, ex, stars, ia, ib, dx, dy, P)
            R = dict(fc=fc, sc=sc, res=res, ia=ia, ib=ib, va=va, vb=vb, pred=pred, rows=None, target=-1, pred_dI=np.nan, Sat=None)
            runs[key] = R
            groups, nm = B.matched_groups(ex, va, vb, ra0, dec0)
            P["matched_exposure_pairs"] = nm
            if nm < 3:
                P["dropped"] = "few matched exposures"; log["pairs"].append(P); continue
            try:
                ctx = detect_groups(field, groups, va, vb, SIGMA)
            except Exception as exc:
                P["dropped"] = f"detect failed {exc}"; log["pairs"].append(P); continue
            if ctx is None:
                P["dropped"] = "no noise"; log["pairs"].append(P); continue
            R["rows"] = B.feature_rows(ctx, va, vb)
            R["Sat"] = s_at(ctx, stars["ra"][cv], stars["dec"][cv])
            P["detections"] = len(R["rows"])
            log["pairs"].append(P)
    # ---------------- phase-targeted pairs (A2)
    # For each OGLE pulsator / eclipsing binary with a usable ephemeris: every exposure pair (k, j) from two DIFFERENT
    # visits, same detector, matched at the star's own wavelength (|d ln lambda| < TOL), gets a predicted IR magnitude
    # difference dm = (m(t_j) - m(t_k)) * IRSCALE.  Pairs with sign*dm >= PH_MIN_DMAG (sign = the more populated side) are
    # taken greedily by |dm|, each exposure at most once -> exposure sets A (k) and B (j), which may mix visits.  The
    # measurement (pair ratios, local zero point, noise model on ordinary stars measured on the SAME exposures) and a
    # matched co-add + ZOGY are run on A vs B; only rows assigned to the target star are kept.
    if phase:
        vis = np.array([e["visit"] for e in ex]); det_ = np.array([e["det"] for e in ex]); tt = np.array([e["mjd"] for e in ex])
        okvis = np.array([len(vidx[v]) >= MIN_VISIT for v in range(nvis)])
        for s in np.where([o is not None and o.get("unified_class") in IRSCALE for o in stars["ogle_row"]])[0]:
            o = stars["ogle_row"][s]
            P = dict(target=str(o["ident"]), star=int(s), cls=o["unified_class"], type=o.get("ogle_type"), I=fnum(o.get("I_mean")))
            if not (fnum(o.get("I_mean")) <= PH_MAX_I):
                P["dropped"] = f"I > {PH_MAX_I}"; log["phase_pairs"].append(P); continue
            m_all = lc_model(o, tt)
            if m_all is None:
                P["dropped"] = "no ephemeris"; log["phase_pairs"].append(P); continue
            if phase_sigma(o, tt.max()) > 0.05:
                P["dropped"] = "phase uncertainty > 0.05"; log["phase_pairs"].append(P); continue
            good = np.isfinite(F[s]) & np.isfinite(L[s]) & okvis[vis]
            cand = []
            for d in range(1, 7):
                idx = np.where(good & (det_ == d))[0]
                if len(idx) < 2:
                    continue
                dl = np.abs(L[s, idx][:, None] - L[s, idx][None, :])
                ii, jj = np.where((dl < TOL) & (vis[idx][:, None] != vis[idx][None, :]))
                for i, j in zip(ii, jj):
                    k1, k2 = idx[i], idx[j]
                    if k1 < k2:
                        cand.append((k1, k2, (m_all[k2] - m_all[k1]) * IRSCALE[o["unified_class"]]))
            if not cand:
                P["dropped"] = "no matched cross-visit exposure pairs"; log["phase_pairs"].append(P); continue
            dm = np.array([c[2] for c in cand])
            npos, nneg = int((dm >= PH_MIN_DMAG).sum()), int((dm <= -PH_MIN_DMAG).sum())
            sgn = 1 if npos >= nneg else -1
            sel, used = [], set()
            for i in np.argsort(-sgn * dm):
                if sgn * dm[i] < PH_MIN_DMAG or len(sel) >= PH_MAX_PAIRS:
                    break
                k1, k2, _ = cand[i]
                # orient so that A -> B has predicted change sgn (fainter in B for sgn=+1): A = k1, B = k2
                if k1 in used or k2 in used:
                    continue
                used.update((k1, k2)); sel.append((k1, k2, dm[i]))
            P.update(n_cand=len(cand), n_sel=len(sel))
            if len(sel) < PH_MIN_PAIRS:
                P["dropped"] = f"<{PH_MIN_PAIRS} phase-selected pairs"; log["phase_pairs"].append(P); continue
            ia = sorted({k for k, _, _ in sel}); ib = sorted({j for _, j, _ in sel})
            pdm = float(np.median([x for _, _, x in sel]))
            va, vb = "phA", "phB"
            key = f"ph:{o['ident']}"
            P.update(pair=key, pred_dI=pdm, visits_A=sorted({int(vis[k]) for k in ia}), visits_B=sorted({int(vis[k]) for k in ib}))
            fc, sc, res, pred = measure(F, E, L, ex, stars, ia, ib, dx, dy, P)
            R = dict(fc=fc, sc=sc, res=res, ia=ia, ib=ib, va=va, vb=vb, pred=pred, rows=None, target=int(s), pred_dI=pdm, Sat=None)
            runs[key] = R
            groups = {va: [], vb: []}
            for n_, (k, j, _) in enumerate(sel):
                band = f"SPHEREx-D{ex[k]['det']}"
                groups[va].append(dict(path=ex[k]["path"], band=band, mjd=ex[k]["mjd"], obs_id=ex[k]["obs"], index=n_ + 1, epoch=va))
                groups[vb].append(dict(path=ex[j]["path"], band=band, mjd=ex[j]["mjd"], obs_id=ex[j]["obs"], index=n_ + 1, epoch=vb))
            field["epoch_mjd"][va] = float(np.mean(tt[ia])); field["epoch_mjd"][vb] = float(np.mean(tt[ib]))
            try:
                ctx = detect_groups(field, groups, va, vb, SIGMA)
            except Exception as exc:
                P["dropped"] = f"detect failed {exc}"; log["phase_pairs"].append(P); continue
            if ctx is None:
                P["dropped"] = "no noise"; log["phase_pairs"].append(P); continue
            R["rows"] = B.feature_rows(ctx, va, vb)
            R["Sat"] = s_at(ctx, stars["ra"][cv], stars["dec"][cv])
            P["detections"] = len(R["rows"]); P["fc_A"] = float(fc["A"][s]); P["sig_A"] = float(fc["A"][s] / sc["A"][s])
            log["phase_pairs"].append(P)
    # constancy across regular visit pairs (E1)
    chi2 = np.full(ns, np.nan)
    reg = [R for k, R in runs.items() if not k.startswith("ph:")]
    if reg:
        S2 = np.array([(R["fc"]["all"] / R["sc"]["all"]) ** 2 for R in reg])
        with np.errstate(all="ignore"):
            chi2 = np.nanmean(S2, 0)
    # ---------------- detector numbers at every detection position (one extra photometry pass)
    allpos = [(key, i, r["ra"], r["dec"]) for key, R in runs.items() if R["rows"] for i, r in enumerate(R["rows"])]
    detinfo = {}
    if allpos:
        Fd, Ed, Ld = B.photometry(ex, np.array([p[2] for p in allpos]), np.array([p[3] for p in allpos]))
        bykey = {}
        for n_, (key, i, _, _) in enumerate(allpos):
            bykey.setdefault(key, []).append((n_, i))
        for key, lst in bykey.items():
            R = runs[key]
            idx = [n_ for n_, _ in lst]
            lnr, err, npr = det_numbers(Fd, Ed, Ld, ex, R["ia"], R["ib"], idx)
            zp = float(np.nanmedian(R["pred"])) if np.isfinite(R["pred"]).any() else 0.0
            for (n_, i), a, b_, c in zip(lst, lnr, err, npr):
                detinfo[(key, i)] = (pick_detector(a, b_, c, zp), a - zp, c)
    # ---------------- label each detection (Track 2 rules)
    st_tree = cKDTree(np.c_[stars["ra"] * c0, stars["dec"]]) if ns else None
    fun = dict(detections=0, no_star=0, few_matches=0, catvar=0, ordinary=0, changed_real=0, steady=0, catalogued_quiet=0,
               grey_zone=0, uncatalogued_change=0, blended=0, phase_rows=0)
    keys = ("X", "stamps", "y", "kind", "src", "inj_snr", "extra", "CF", "COL", "ra", "dec", "label4", "weight", "provenance", "fc_A",
            "fc_B", "fc_all", "sig", "sig_B", "sig_all", "n_A", "n_B", "n_visits", "chi2_const", "pair", "dominance", "gmag", "bprp",
            "vtype", "vamp", "star_id", "sep_arcsec", "zp_n", "scatter",
            "mode", "detector", "star_uid", "vclass", "ptarget", "pred_dI", "t_A", "t_B", "det_lnr", "det_npairs", "coll_B")
    out = {k: [] for k in keys}
    zpn = {P["pair"]: P.get("ensemble", 0) for P in log["pairs"] + log["phase_pairs"] if "pair" in P}
    for key, R in runs.items():
        if not R["rows"]:
            continue
        fc, sc, res = R["fc"], R["sc"], R["res"]
        tA = float(np.mean([ex[k]["mjd"] for k in R["ia"]])); tB = float(np.mean([ex[k]["mjd"] for k in R["ib"]]))
        collB = ",".join(sorted({ex[k]["coll"].replace("spherex_", "") for k in R["ia"] + R["ib"]}))
        for i, r in enumerate(R["rows"]):
            lab, src, w, prov, s = "none", SRC["unl"], 0.0, "", -1
            sep = np.nan
            if st_tree is not None:
                cand = st_tree.query_ball_point([r["ra"] * c0, r["dec"]], 6.0 / 3600)
                if cand:
                    cand = np.array(cand)
                    seps = np.hypot((stars["ra"][cand] - r["ra"]) * c0, stars["dec"][cand] - r["dec"]) * 3600
                    isv = stars["is_var"][cand]
                    if isv.any():
                        k = cand[isv][np.argmin(seps[isv])]
                    else:
                        c4 = cand[seps <= 4.0]
                        k = c4[np.nanargmin(np.where(np.isfinite(stars["gmag"][c4]), stars["gmag"][c4], 99))] if len(c4) else -1
                    s = int(k)
                    if s >= 0:
                        sep = float(np.hypot((stars["ra"][s] - r["ra"]) * c0, stars["dec"][s] - r["dec"]) * 3600)
            if R["target"] >= 0 and s != R["target"]:
                continue                                   # phase-targeted run: keep only the target star's rows
            fun["detections"] += 1
            if R["target"] >= 0:
                fun["phase_rows"] += 1
            if s < 0:
                fun["no_star"] += 1
            else:
                f_a = fc["A"][s]
                sg_a = f_a / sc["A"][s] if np.isfinite(sc["A"][s]) else np.nan
                nA = res["A"][1][s]
                prov = ",".join(sorted(stars["prov"][s]))
                if nA < 2 or not np.isfinite(f_a):
                    fun["few_matches"] += 1
                elif stars["is_var"][s]:
                    fun["catvar"] += 1
                    pv = stars["prov"][s]
                    src = SRC["vsx"] if "vsx" in pv else SRC["gaia"] if ("gaia_cls" in pv or "gaia_flag" in pv) else \
                        SRC["asassn"] if "asassn" in pv else SRC["ogle"]
                    if abs(f_a) >= 0.10 and abs(sg_a) >= 3:
                        lab = "changed_real"
                        w = float(np.clip(min(1, (abs(sg_a) - 2) / 3) * min(1, (abs(f_a) - 0.08) / 0.07), 0.1, 1))
                    elif abs(f_a) + 2 * sc["A"][s] < 0.10:
                        lab = "catalogued_quiet"; w = 0.0
                    else:
                        lab = "grey_zone"
                elif not stars["near_var"][s]:
                    fun["ordinary"] += 1
                    multi_ok = not (nvis >= 3 and np.isfinite(chi2[s]) and chi2[s] > 9)
                    if abs(f_a) < 0.03 and abs(f_a) + 2 * sc["A"][s] < 0.10 and multi_ok:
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
            dinf = detinfo.get((key, i), ("", np.full(6, np.nan), np.zeros(6, int)))
            for k_, v in (("X", r["X"]), ("stamps", r["stamp"]), ("CF", r["CF"]), ("COL", r["COL"]), ("kind", r["kind"]), ("ra", r["ra"]),
                          ("dec", r["dec"]), ("label4", lab), ("weight", w), ("provenance", prov), ("y", y), ("src", src),
                          ("inj_snr", np.nan), ("pair", key), ("n_visits", nvis), ("sep_arcsec", sep), ("mode", "coadd"),
                          ("detector", dinf[0]), ("det_lnr", np.asarray(dinf[1], np.float32)), ("det_npairs", np.asarray(dinf[2], np.int16)),
                          ("ptarget", int(R["target"] >= 0)), ("pred_dI", R["pred_dI"]), ("t_A", tA), ("t_B", tB), ("coll_B", collB)):
                out[k_].append(v)
            if s >= 0:
                vals = dict(extra=fc["A"][s], fc_A=fc["A"][s], fc_B=fc["B"][s], fc_all=fc["all"][s],
                            sig=fc["A"][s] / sc["A"][s], sig_B=fc["B"][s] / sc["B"][s], sig_all=fc["all"][s] / sc["all"][s],
                            n_A=res["A"][1][s], n_B=res["B"][1][s], chi2_const=chi2[s], dominance=stars["dom"][s], gmag=stars["gmag"][s],
                            bprp=stars["bprp"][s], vtype=stars["vtype"][s], vamp=stars["vamp"][s], star_id=s, zp_n=zpn.get(key, 0),
                            scatter=sc["A"][s], star_uid=stars["uid"][s], vclass=stars["vclass"][s])
            else:
                vals = dict(extra=np.nan, fc_A=np.nan, fc_B=np.nan, fc_all=np.nan, sig=np.nan, sig_B=np.nan, sig_all=np.nan, n_A=0, n_B=0,
                            chi2_const=np.nan, dominance=np.nan, gmag=np.nan, bprp=np.nan, vtype="", vamp=np.nan, star_id=-1, zp_n=0,
                            scatter=np.nan, star_uid="", vclass="none")
            for k_, v in vals.items():
                out[k_].append(v)
    log["funnel"] = fun
    # ---------------- star table: every catalogued variable x every run (detected or not) -> funnel
    det_stars = {}
    for i in range(len(out["star_id"])):
        det_stars.setdefault(out["pair"][i], set()).add(int(out["star_id"][i]))
    detpos = {}
    for key, R in runs.items():
        if R["rows"]:
            detpos[key] = np.array([[r["ra"], r["dec"]] for r in R["rows"]])
    T = []
    for key, R in runs.items():
        fc, sc, res = R["fc"], R["sc"], R["res"]
        Sv, Ss = R["Sat"] if R["Sat"] is not None else (np.full(len(cv), np.nan), np.zeros(len(cv)))
        cand = cv if R["target"] < 0 else np.array([R["target"]])
        for ci, s in enumerate(cand):
            jj = ci if R["target"] < 0 else int(np.where(cv == s)[0][0])
            nd = np.nan
            if key in detpos:
                nd = float(np.min(np.hypot((detpos[key][:, 0] - stars["ra"][s]) * c0, detpos[key][:, 1] - stars["dec"][s])) * 3600)
            T.append((key, s, stars["uid"][s], stars["ra"][s], stars["dec"][s], stars["gmag"][s], stars["dom"][s], ",".join(sorted(stars["prov"][s])),
                      stars["vtype"][s], stars["vclass"][s], stars["vamp"][s], fc["A"][s], fc["A"][s] / sc["A"][s], fc["all"][s],
                      fc["all"][s] / sc["all"][s], res["A"][1][s], int(R["rows"] is not None and s in det_stars.get(key, ())),
                      int(R["rows"] is not None), Sv[jj], Ss[jj], nd, int(R["target"] >= 0), R["pred_dI"]))
    cols = ("pair", "star", "uid", "ra", "dec", "gmag", "dom", "prov", "vtype", "vclass", "vamp", "fc_A", "sig_A", "fc_all", "sig_all", "n_A",
            "detected", "ran_detection", "S_at_star", "S_sign", "nearest_det_arcsec", "ptarget", "pred_dI")
    strc = ("pair", "prov", "vtype", "vclass", "uid")
    np.savez_compressed(os.path.join(STT, f"{patch}.npz"),
                        **({c: np.array([t[k] for t in T], dtype=(str if c in strc else float)) for k, c in enumerate(cols)} if T else {}))
    if out["X"]:
        arr = {}
        for k, v in out.items():
            if k == "stamps":
                arr[k] = np.stack(v).astype(np.float16)
            elif k in ("X", "CF", "COL", "det_lnr"):
                arr[k] = np.stack(v).astype(np.float32)
            elif k == "det_npairs":
                arr[k] = np.stack(v).astype(np.int16)
            elif k in ("label4", "provenance", "pair", "vtype", "mode", "detector", "star_uid", "vclass", "coll_B"):
                arr[k] = np.array(v, dtype=str)
            elif k in ("y", "kind", "src", "ptarget"):
                arr[k] = np.array(v, np.int8)
            elif k in ("t_A", "t_B"):
                arr[k] = np.array(v, np.float64)
            else:
                arr[k] = np.array(v, np.float32)
        np.savez_compressed(os.path.join(OUT, f"{patch}.npz"), **arr)
    log["seconds"] = round(time.time() - t0)
    json.dump(log, open(os.path.join(LOG, f"{patch}.json"), "w"), indent=1, default=str)
    return log


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if SIGMA is not None:
        args = [a for a in args if a != f"{SIGMA:g}" and a != str(SIGMA)]
    for p in args:
        try:
            Lg = run(p, phase="--nophase" not in sys.argv)
            print(p, Lg["n_visits"], Lg["funnel"], Lg["seconds"], "s", flush=True)
        except Exception:
            print(p, "FAILED", traceback.format_exc(), flush=True)
