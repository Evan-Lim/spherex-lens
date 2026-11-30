"""astexam8 labeller: raw field file (Track 3 astexam7 or track5 raw8) + spec + partner-epoch JPL list + FLAGS ->
track5/astexam8/<field>.npz with every astexam7 key and:
  mode ("single", per row), detector (1-6, per row), sky_group, glitch_type (per row, "" if not glitch),
  glitch_rule ("a" flags / "b" bright-star residual / "ab"), ast_side ("target"/"partner"/""),
  partner_asteroids_checked (True when the partner JPL list exists), n_ast_in_field (both epochs), flux_epoch.
Labels (precedence asteroid > steady > glitch > unknown):
  asteroid 20 / asteroid_uncertain 27 / asteroid_toofaint 28: Track 3 rule, now at BOTH epochs (target + partner).
  steady_star 26: Track 3 rule; the 30" asteroid veto now uses both epochs.
  glitch 50 (y=0): no Gaia G<=20 within 6", no known asteroid (any V) within 12.3" at either epoch, and
     (a) artefact FLAGS planes in the core (r<=2 native px) of the exposure holding the detection's flux
         (+blob -> later epoch, -blob -> earlier epoch, dipole/other -> both), OR
     (b) a Gaia G<=10 star within 30".
    python label5.py [old|new|all]
"""
import glob
import json
import math
import os
import sys
import warnings
from concurrent.futures import ProcessPoolExecutor

import t5
from t5 import np
warnings.filterwarnings("ignore")

OUT = os.path.join(t5.HERE, "astexam8"); os.makedirs(OUT, exist_ok=True)
PART = os.path.join(t5.CACHE, "partner_ast")
SRC = {"asteroid": 20, "gaia_var": 21, "vsx": 22, "unknown": 25, "steady_star": 26, "asteroid_uncertain": 27,
       "asteroid_toofaint": 28, "glitch": 50}
CORE_R = 2.0
BRIGHT_G, BRIGHT_R = 10.0, 30.0
STAR_G, STAR_R = 20.0, 6.0


def numbered(designation):
    s = str(designation).strip()
    return s[:1].isdigit() and " " in s and not s.split(" ")[0].startswith(("19", "20")) or \
        (s.split(" ")[0].isdigit() and "(" in s)


def load_exposure(path):
    from astropy.io import fits
    from astropy.wcs import WCS
    with fits.open(path) as h:
        fl = h["FLAGS"].data.astype(np.int64)
        w = WCS(h["IMAGE"].header)
    return fl, w


def core_flags(fl, w, ra, dec, r=CORE_R):
    """OR of FLAGS within r native px of (ra, dec); (value, inside)."""
    try:
        x, y = w.all_world2pix([[ra, dec]], 0, tolerance=1e-8, maxiter=100, quiet=True)[0]
    except Exception:
        x, y = w.wcs_world2pix([[ra, dec]], 0)[0]
    if not (np.isfinite(x) and np.isfinite(y)):
        return 0, False
    H, W = fl.shape
    xi, yi = int(round(x)), int(round(y))
    if not (0 <= xi < W and 0 <= yi < H):
        return 0, False
    v = 0
    R = int(math.ceil(r))
    for dy in range(-R, R + 1):
        for dx in range(-R, R + 1):
            if dx * dx + dy * dy <= r * r + 1e-9:
                X, Y = xi + dx, yi + dy
                if 0 <= X < W and 0 <= Y < H:
                    v |= int(fl[Y, X])
    return v, True


def glitch_type_of(v):
    for b, name in t5.ARTEFACT_PRIORITY:
        if v & (1 << b):
            return name
    return ""


class StarIndex:
    def __init__(self, rows):
        self.ra = np.array([r["ra"] for r in rows], float) if rows else np.zeros(0)
        self.dec = np.array([r["dec"] for r in rows], float) if rows else np.zeros(0)
        self.g = np.array([r.get("gmag", 99) if r.get("gmag") is not None else 99 for r in rows], float) if rows else np.zeros(0)

    def near(self, ra, dec, rad, gmax):
        if not len(self.ra):
            return np.zeros(0, int)
        c = math.cos(math.radians(dec))
        d = np.hypot(((self.ra - ra + 180) % 360 - 180) * c, self.dec - dec) * 3600
        return np.where((d <= rad) & (self.g <= gmax))[0]


def gaia_steady(det_ra, det_dec, cats, ast_all, gconst, cmod_dom):
    import build3
    return build3._gaia_steady(det_ra, det_dec, cats, ast_all, gconst, cmod_dom)


def label_field(raw_path, spec_path, mode="single"):
    name = os.path.basename(raw_path)[:-4]
    z = np.load(raw_path, allow_pickle=False)
    D = {k: z[k] for k in z.files}
    spec = json.load(open(spec_path))
    n = len(D["y"])
    exps = sorted(spec["exposures"], key=lambda e: e["epoch"])
    ea, eb = exps[0]["epoch"], exps[-1]["epoch"]
    pexp = [x for x in exps if x.get("role") == "partner"][0]
    texp = [x for x in exps if x.get("role") == "target"][0]
    ast = {int(k): list(v) for k, v in (spec.get("asteroids") or {}).items()}
    pp = os.path.join(PART, f"{name}.json")
    checked = os.path.exists(pp)
    if checked:
        ast[int(pexp["epoch"])] = json.load(open(pp))["asteroids"]
    ast_all = [q for v in ast.values() for q in v]
    from catalog_tools import propagate_catalogs
    cats = propagate_catalogs(spec["catalogs"], exps[-1]["mjd"])
    G = StarIndex(cats.get("gaia") or [])
    fl = {}
    for x in exps:
        try:
            fl[x["epoch"]] = load_exposure(x["path"])
        except Exception:
            fl[x["epoch"]] = None
    y = np.full(n, -1, np.int8); src = np.full(n, SRC["unknown"], np.int8); extra = np.zeros(n, np.float32)
    vm = np.full(n, np.nan, np.float32); rate = np.full(n, np.nan, np.float32); aep = np.full(n, -1, np.int8)
    asep = np.full(n, np.nan, np.float32); des = np.array([""] * n, dtype="<U40"); side = np.array([""] * n, dtype="<U8")
    gtype = np.array([""] * n, dtype="<U24"); grule = np.array([""] * n, dtype="<U2")
    flux_ep = np.full(n, -1, np.int8); core_bits = np.zeros(n, np.int64); core1_bits = np.zeros(n, np.int64)
    for i in range(n):
        ra, dec, kind = float(D["ra"][i]), float(D["dec"][i]), int(D["kind"][i])
        best = None
        for e in (ea, eb):
            for q in ast.get(e, []):
                s_ = t5.sep(ra, dec, q["ra"], q["dec"])
                if s_ <= 12.3 and (best is None or s_ < best[0]):
                    best = (s_, e, q)
        if best is not None:
            s_, e, q = best
            v = q.get("v_mag") if q.get("v_mag") is not None else np.nan
            vm[i] = v; rate[i] = math.hypot(q.get("ra_rate_arcsec_h") or 0, q.get("dec_rate_arcsec_h") or 0)
            aep[i] = e; asep[i] = s_; des[i] = q["designation"]
            side[i] = "target" if e == texp["epoch"] else "partner"
            star_under = len(G.near(ra, dec, 6.0, 19.5)) > 0
            if star_under or (np.isfinite(v) and v > 19.0):
                lab = "asteroid_uncertain"
            elif np.isfinite(v) and v <= 20.5 and numbered(q["designation"]):
                lab = "asteroid"
            elif np.isfinite(v) and v > 20.5:
                lab = "asteroid_toofaint"
            else:
                lab = "asteroid_uncertain"
            src[i] = SRC[lab]; y[i] = 1 if lab == "asteroid" else -1; extra[i] = s_
            continue
        dom = float(D["COL"][i][3]) if np.isfinite(D["COL"][i][3]) else None
        st = gaia_steady(ra, dec, cats, ast_all, spec.get("gaia_const") or {}, dom)
        if st is not None:
            src[i] = SRC[st[0]]
            if st[0] == "steady_star":
                y[i] = 0; extra[i] = float(st[1])
            continue
        # ---- glitch rule
        if len(G.near(ra, dec, STAR_R, STAR_G)):
            continue
        if any(t5.sep(ra, dec, q["ra"], q["dec"]) <= 12.3 for q in ast_all):
            continue
        eps = [eb] if kind == 1 else ([ea] if kind == 2 else [ea, eb])
        flux_ep[i] = eps[0] if len(eps) == 1 else 0
        v = 0; v1 = 0
        for e in eps:
            if fl.get(e) is not None:
                v |= core_flags(*fl[e], ra, dec)[0]
                v1 |= core_flags(*fl[e], ra, dec, r=1.0)[0]
        core_bits[i] = v; core1_bits[i] = v1
        ga = glitch_type_of(v & t5.ARTEFACT_MASK)
        gb = len(G.near(ra, dec, BRIGHT_R, BRIGHT_G)) > 0
        if ga or gb:
            y[i] = 0; src[i] = SRC["glitch"]
            gtype[i] = ga if ga else "bright_star_residual"
            grule[i] = ("a" if ga else "") + ("b" if gb else "")
    out = {k: D[k] for k in D}
    out.update(y=y, src=src, extra=extra, vmag=vm, rate_arcsec_per_hr=rate, ast_epoch=aep, ast_sep_arcsec=asep,
               designation=des, ast_side=side, glitch_type=gtype, glitch_rule=grule, flux_epoch=flux_ep,
               glitch_conf=np.array([t5.glitch_conf(a_, b_) for a_, b_ in zip(gtype, grule)], dtype="<U4"),
               lbl_core_flag_bits=core_bits, lbl_core1_flag_bits=core1_bits,
               mode=np.array([mode] * n), detector=np.full(n, int(spec["band"][-1]), np.int8),
               sky_group=np.array(spec.get("sky_group", spec.get("group"))),
               group=np.array(spec.get("group", name)), band=np.array(spec.get("band", "")),
               n_ast_in_field=np.array([len(ast.get(ea, [])), len(ast.get(eb, []))]),
               dlnlam=np.array(spec.get("dlnlam", np.nan), np.float32), side=np.array(spec.get("side", "")),
               lam_um=np.array([x.get("lam_um", np.nan) for x in exps], np.float32),
               partner_asteroids_checked=np.array(bool(checked)),
               field_origin=np.array("astexam7" if name.startswith("A7_") else "track5"),
               rebuilt_t3fix=np.array("raw8_t3fix" in raw_path))
    np.savez_compressed(os.path.join(OUT, f"{name}.npz"), **out)
    return name, {int(k): int((src == k).sum()) for k in np.unique(src)}, int(checked)


def jobs(which):
    J = []
    if which in ("old", "all"):
        for p in sorted(glob.glob(os.path.join(t5.T3, "astexam7", "*.npz"))):
            sp = os.path.join(t5.T3, "specs2", os.path.basename(p)[:-4] + ".json")
            fix = os.path.join(t5.HERE, "raw8_t3fix", os.path.basename(p))
            if os.path.exists(fix):          # 18 astexam7 files are stale (v1 design, not built from their specs2)
                p = fix
            if os.path.exists(sp):
                J.append((p, sp))
    if which in ("new", "all"):
        for p in sorted(glob.glob(os.path.join(t5.HERE, "raw8", "*.npz"))):
            sp = os.path.join(t5.HERE, "specs", os.path.basename(p)[:-4] + ".json")
            if os.path.exists(sp):
                J.append((p, sp))
    return J


def _one(a):
    try:
        return label_field(*a)
    except Exception as e:
        import traceback
        return os.path.basename(a[0]), "FAILED " + traceback.format_exc()[-600:], 0


if __name__ == "__main__":
    J = jobs(sys.argv[1] if len(sys.argv) > 1 else "all")
    print(len(J), "fields", flush=True)
    tot = {}
    with ProcessPoolExecutor(max_workers=int(os.environ.get("WORKERS", "3"))) as ex:
        for name, c, ck in ex.map(_one, J, chunksize=8):
            if isinstance(c, str):
                print(name, c, flush=True); continue
            for k, v in c.items():
                tot[k] = tot.get(k, 0) + v
    print("src totals", tot, flush=True)
