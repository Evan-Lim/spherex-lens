"""A3: single-exposure simulations (sim8_single) injected into REAL single-exposure frame pairs (astexam8 fields),
run through the SAME builder (track3/build3.build via build5) and matched back to the injections.

Every generator injects BOTH classes into the same frames, in equal numbers, with the same flux distribution
(V-equivalent 14-18.5, calibrated per detector in calib5.py), so no field-level property tells the class:
  G1 random sky      src 60 asteroid (y=1)              src 61 cosmic-ray hit (y=0): 1-3 px track + 1.5 % IPC
  G2 near bright star src 62 asteroid 9-30" from a G<=11.5 star (y=1)
                     src 63 bright-star residual (y=0): 'ghost' = star template defocused (sigma 0.7-1.5 px) 9-30"
                            from the star, or 'misregistration' = a*(shift(star, 0.15-0.5 px) - star) on the star
  G3 persistence     src 64 asteroid at random sky (y=1)
                     src 65 persistence ghost (y=0): star template (diffusion-broadened) at bright-star position +
                            previous-exposure pointing step (11.8' within an exposure sequence), amplitude = 1e-4..1e-2 of
                            the star (fallback: virtual star at a random place when no real star maps into the cut-out)
Asteroids: real-star PSF templates taken from the SAME exposure (isolated Gaia G 9.5-14 stars, own sub-pixel phase, no
resampling), scaled to the calibrated flux, trailed along a random direction at 5-80"/h over the exposure time; each
injection goes into one exposure (target or partner, 50/50) -> +blob (later epoch) or -blob (earlier epoch).
Placement avoids known asteroids at both epochs, Gaia G<18 within 20" (G1/G3), existing detections (30") and other
injections (45").
    python sim5.py [n_hosts]
"""
import glob
import json
import math
import os
import sys
import traceback
from concurrent.futures import ProcessPoolExecutor

import numpy as np

import t5
import phot5
import sia5

SIMCUT = os.path.join(t5.HERE, "sim_cut"); os.makedirs(SIMCUT, exist_ok=True)
SIMRAW = os.path.join(t5.HERE, "sim_raw"); os.makedirs(SIMRAW, exist_ok=True)
SIMFLD = os.path.join(t5.HERE, "sim_fields"); os.makedirs(SIMFLD, exist_ok=True)
OUT = os.path.join(t5.HERE, "sim8_single"); os.makedirs(OUT, exist_ok=True)
CAL = json.load(open(os.path.join(t5.CACHE, "calib5.json")))
K_PER_CLASS = int(os.environ.get("K_PER_CLASS", "1"))      # 1 per class: more keeps the field-context (CF) stats realistic
VSLOPE = float(os.environ.get("VSLOPE", "0.35"))             # p(V) ~ 10**(VSLOPE*V) on [VLO, VHI]: more faint than bright, like the sky
VLO, VHI = float(os.environ.get("VLO", "14.0")), float(os.environ.get("VHI", "18.5"))
SRC = {("G1", 1): 60, ("G1", 0): 61, ("G2", 1): 62, ("G2", 0): 63, ("G3", 1): 64, ("G3", 0): 65}


def spec_for(name):
    for d in (os.path.join(t5.HERE, "specs"), os.path.join(t5.T3, "specs2")):
        p = os.path.join(d, name + ".json")
        if os.path.exists(p):
            return json.load(open(p))
    return None


def flux_for_v(det, v, rng):
    c = CAL[str(det)]
    lr = c["log_ratio_med"] if c["log_ratio_med"] is not None else 0.3
    sd = 1.4826 * (c["log_ratio_mad"] or 0.1)
    return 10 ** (c["c_star"] + lr + rng.normal(0, min(sd, 0.3)) - 0.4 * v)


def gauss_kernel(sig):
    h = max(2, int(math.ceil(3 * sig)))
    yy, xx = np.mgrid[-h:h + 1, -h:h + 1]
    k = np.exp(-(xx ** 2 + yy ** 2) / (2 * sig ** 2))
    return k / k.sum()


def add_stamp(img, st, xc, yc):
    """add stamp centred on integer pixel (xc, yc) with clipping."""
    h = st.shape[0] // 2
    H, W = img.shape
    y0, y1 = yc - h, yc + h + 1; x0, x1 = xc - h, xc + h + 1
    sy0, sx0 = max(0, -y0), max(0, -x0)
    sy1, sx1 = st.shape[0] - max(0, y1 - H), st.shape[1] - max(0, x1 - W)
    img[max(0, y0):min(H, y1), max(0, x0):min(W, x1)] += st[sy0:sy1, sx0:sx1]


def trail(st, length_px, ang):
    from scipy.ndimage import shift
    if length_px < 0.05:
        return st
    n = 5
    acc = np.zeros_like(st)
    for k in range(n):
        f = (k / (n - 1) - 0.5) * length_px
        acc += shift(st, (f * math.sin(ang), f * math.cos(ang)), order=3, mode="constant")
    return acc / n


def cosmic(F, rng):
    st = np.zeros((7, 7))
    L = rng.choice([1, 2, 3], p=[0.6, 0.3, 0.1])
    ang = rng.uniform(0, math.pi)
    pts = {(3, 3)}
    for k in range(1, L):
        pts.add((3 + int(round(k * math.sin(ang))), 3 + int(round(k * math.cos(ang)))))
    w = rng.dirichlet(np.ones(len(pts)) * 2)
    for (yy, xx), ww in zip(sorted(pts), w):
        st[yy, xx] += F * ww
    ipc = rng.uniform(0.01, 0.025)
    out = st.copy()
    out[1:, :] += ipc * st[:-1, :]; out[:-1, :] += ipc * st[1:, :]; out[:, 1:] += ipc * st[:, :-1]; out[:, :-1] += ipc * st[:, 1:]
    return out * (F / out.sum())


def host_list(n_hosts, seed=0):
    files = sorted(glob.glob(os.path.join(t5.HERE, "astexam8", "*.npz")))
    by = {}
    for f in files:
        name = os.path.basename(f)[:-4]
        z = np.load(f)
        by.setdefault(str(z["group"]), []).append(name)
    rng = np.random.default_rng(seed)
    out = []
    groups = sorted(by)
    per = max(1, int(math.ceil(n_hosts / max(1, len(groups)))))
    for g in groups:
        L = by[g]
        rng.shuffle(L)
        out += L[:per]
    rng.shuffle(out)
    return out[:n_hosts]


def place_ok(x, y, taken, cut, margin=10):
    if not (margin <= x < cut.W - margin and margin <= y < cut.H - margin):
        return False
    for (tx, ty, r) in taken:
        if math.hypot(x - tx, y - ty) * 6.15 < r:
            return False
    return True


def run_host(name, gen, seed, rep=0):
    rng = np.random.default_rng(seed)
    spec = spec_for(name)
    raw = np.load(os.path.join(t5.HERE, "astexam8", f"{name}.npz"))
    det = int(spec["band"][-1])
    exps = sorted(spec["exposures"], key=lambda e: e["epoch"])
    cuts = {e["epoch"]: phot5.Cut(e["path"]) for e in exps}
    gaia = spec["catalogs"]["gaia"]
    tmpl = {e: phot5.templates(c, gaia) for e, c in cuts.items()}
    allt = [t for v in tmpl.values() for t in v]
    if not allt:
        return None, "no PSF template"
    for e in tmpl:
        if not tmpl[e]:
            tmpl[e] = allt                     # fallback: templates of the other exposure (same detector)
    ref = cuts[exps[0]["epoch"]]
    # forbidden zones (native px of the first cut-out; cut-outs share centre within ~1 px)
    taken = []
    for i in range(len(raw["y"])):
        x, y = ref.pix(raw["ra"][i], raw["dec"][i]); taken.append((x[0], y[0], 15.0))
    part = os.path.join(t5.CACHE, "partner_ast", f"{name}.json")
    asts = [q for v in spec["asteroids"].values() for q in v] + (json.load(open(part))["asteroids"] if os.path.exists(part) else [])
    for q in asts:
        x, y = ref.pix(q["ra"], q["dec"]); taken.append((x[0], y[0], 30.0))
    g = np.array([s["gmag"] for s in gaia]); gra = np.array([s["ra"] for s in gaia]); gde = np.array([s["dec"] for s in gaia])
    gx, gy = ref.pix(gra, gde)
    faint_zone = [(gx[k], gy[k], 6.0) for k in np.where(g <= 19.5)[0]]       # same veto as the real asteroid label
    star6 = [(gx[k], gy[k], 6.0) for k in np.where(g <= 20)[0]]
    bright = [k for k in np.where(g <= 12.5)[0] if 0 <= gx[k] < ref.W and 0 <= gy[k] < ref.H]
    inj = []
    classes = (1, 0)
    if os.environ.get("ONE_PER_RUN") == "1":       # one injected object per run (class alternates over reps/hosts)
        classes = ((rep + seed // 1000) % 2,)
    for cls in classes:
        for k in range(K_PER_CLASS):
            e = exps[rng.integers(0, 2)]["epoch"]
            u = rng.random(); a_ = VSLOPE
            v = math.log10(u * (10 ** (a_ * VHI) - 10 ** (a_ * VLO)) + 10 ** (a_ * VLO)) / a_
            F = flux_for_v(det, v, rng)
            rec = dict(cls=cls, epoch=int(e), v=float(v), flux=float(F), variant="", rate=np.nan)
            pos = None
            u_var = rng.random()
            if gen == "G1" and cls == 0 and u_var < 0.3:
                st13 = [k_ for k_ in np.where(g <= 13.0)[0] if 8 <= gx[k_] < ref.W - 8 and 8 <= gy[k_] < ref.H - 8]
                if st13:
                    s_ = st13[rng.integers(0, len(st13))]
                    pos = (float(gx[s_]), float(gy[s_])); rec["variant"] = "misregistration"; rec["star"] = int(s_); rec["match_r"] = 30.0
            if gen == "G1" and cls == 0 and pos is None and u_var < 0.45:
                W_ = spec["catalogs"].get("wise") or []
                wr = np.array([w_["ra"] for w_ in W_]); wd = np.array([w_["dec"] for w_ in W_]); w1 = np.array([w_.get("w1", 99) for w_ in W_])
                if len(W_):
                    wx, wy = ref.pix(wr, wd)
                    cand = np.where((w1 > 11.5) & (w1 < 16.5) & (wx > 12) & (wx < ref.W - 12) & (wy > 12) & (wy < ref.H - 12))[0]
                    rng.shuffle(cand)
                    for k_ in cand[:200]:
                        if place_ok(wx[k_], wy[k_], taken + star6, ref):
                            pos = (float(wx[k_]), float(wy[k_])); rec["variant"] = "source_residual"; rec["match_r"] = 15.0
                            rec["w1"] = float(w1[k_]); break
            if gen == "G1" and cls == 0 and pos is None and u_var < 0.9:
                c_ = cuts[e]
                fy, fx = np.nonzero((c_.flags & t5.ARTEFACT_MASK) != 0)
                okf = (fx > 12) & (fx < c_.W - 12) & (fy > 12) & (fy < c_.H - 12)
                fy, fx = fy[okf], fx[okf]
                for _try in range(100):
                    if not len(fx):
                        break
                    j_ = rng.integers(0, len(fx)); r_ = rng.uniform(0.5, 2.0); a_ = rng.uniform(0, 2 * math.pi)
                    x, y = fx[j_] + r_ * math.cos(a_), fy[j_] + r_ * math.sin(a_)
                    ra_, de_ = c_.sky(x, y); x, y = ref.pix(ra_[0], de_[0]); x, y = float(x[0]), float(y[0])
                    if place_ok(x, y, taken + star6, ref):
                        pos = (x, y); rec["variant"] = "flag_edge"; break
            for _try in range(200):
                if gen == "G2" or (gen == "G3" and cls == 0) or pos is not None:
                    break
                x = rng.uniform(10, ref.W - 10); y = rng.uniform(10, ref.H - 10)
                if place_ok(x, y, taken + faint_zone, ref):
                    pos = (x, y); break
            if gen == "G2":
                if not bright:
                    return None, "no bright star"
                for _try in range(200):
                    s = bright[rng.integers(0, len(bright))]
                    if cls == 0 and rng.random() < 0.75:
                        pos = (gx[s], gy[s]); rec["variant"] = "misregistration"; rec["star"] = int(s); rec["match_r"] = 30.0; break
                    r = rng.uniform(9, 30) / 6.15; a = rng.uniform(0, 2 * math.pi)
                    x, y = gx[s] + r * math.cos(a), gy[s] + r * math.sin(a)
                    if place_ok(x, y, taken + star6, ref):
                        pos = (x, y); rec["variant"] = "ghost_defocused" if cls == 0 else "near_bright_star"; rec["star"] = int(s); break
            if gen == "G3" and cls == 0:
                # previous-exposure pointing step for this exposure
                ex = [x_ for x_ in exps if x_["epoch"] == e][0]
                stepx, stepy = step_vector(spec, ex, ref, rng)
                cand = [k_ for k_ in np.where(g <= 11.5)[0]]
                rng.shuffle(cand)
                for k_ in cand:
                    x, y = gx[k_] + stepx, gy[k_] + stepy
                    if place_ok(x, y, taken + star6, ref):
                        Fs = flux_for_v(det, g[k_] + 0.14, rng) / (10 ** CAL[str(det)]["log_ratio_med"])
                        p = F / Fs
                        if 1e-4 <= p <= 1e-2:
                            pos = (x, y); rec["variant"] = "persistence_star"; rec["pers_frac"] = float(p); rec["star"] = int(k_); break
                if pos is None:
                    for _try in range(200):
                        x = rng.uniform(10, ref.W - 10); y = rng.uniform(10, ref.H - 10)
                        if place_ok(x, y, taken + star6, ref):
                            pos = (x, y); rec["variant"] = "persistence_virtual"; break
            if pos is None:
                continue
            taken.append((pos[0], pos[1], 45.0))
            ra, dec = ref.sky(pos[0], pos[1]); rec["ra"], rec["dec"] = float(ra[0]), float(dec[0])
            inj.append(rec)
    if not inj:
        return None, "no placement"
    # ---- inject into copies of the cut-outs
    from astropy.io import fits
    imgs = {e: c.img.copy() for e, c in cuts.items()}
    for rec in inj:
        e = rec["epoch"]; c = cuts[e]
        brighter = [t for t in tmpl[e] if t["flux"] >= rec["flux"]]
        T = brighter[rng.integers(0, len(brighter))] if brighter else max(tmpl[e], key=lambda t: t["flux"])
        x, y = c.pix(rec["ra"], rec["dec"]); x, y = float(x[0]), float(y[0])
        if rec["cls"] == 1:
            rate = rng.uniform(5, 80); rec["rate"] = float(rate)
            texp = float(c.hdr.get("XPOSURE") or 113.6)
            st = trail(T["stamp"], rate * texp / 3600 / 6.15, rng.uniform(0, math.pi)) * (rec["flux"] / T["flux"])
            xc, yc = int(round(x - T["dx"])), int(round(y - T["dy"]))
            add_stamp(imgs[e], st, xc, yc); rec["variant"] = rec["variant"] or "random_sky"
        elif rec["variant"] == "flag_edge":
            from scipy.signal import fftconvolve
            st = fftconvolve(np.pad(T["stamp"], 3), gauss_kernel(rng.uniform(0.3, 1.0)), mode="same") * (rec["flux"] / T["flux"])
            add_stamp(imgs[e], st, int(round(x - T["dx"])), int(round(y - T["dy"])))
        elif gen == "G1" and rec["variant"] != "source_residual":
            st = cosmic(rec["flux"], rng); rec["variant"] = "cosmic_ray"
            add_stamp(imgs[e], st, int(round(x)), int(round(y)))
        elif rec["variant"] == "ghost_defocused":
            from scipy.signal import fftconvolve
            st = fftconvolve(np.pad(T["stamp"], 4), gauss_kernel(rng.uniform(0.7, 1.5)), mode="same") * (rec["flux"] / T["flux"])
            add_stamp(imgs[e], st, int(round(x - T["dx"])), int(round(y - T["dy"])))
        elif rec["variant"] in ("misregistration", "source_residual"):
            from scipy.ndimage import shift
            xi, yi = int(round(x)), int(round(y)); h = 7
            if not (h <= xi < c.W - h and h <= yi < c.H - h):
                continue
            S = c.img[yi - h:yi + h + 1, xi - h:xi + h + 1].copy()
            S = np.where(np.isfinite(S), S, 0.0); S -= np.median(S[0:2, :])
            yy_, xx_ = np.mgrid[-h:h + 1, -h:h + 1]
            if rec["variant"] == "misregistration":
                d = rng.uniform(0.3, 1.0); a = rng.uniform(0, 2 * math.pi)
                R = shift(S, (d * math.sin(a), d * math.cos(a)), order=3, mode="nearest") - S
                R[np.hypot(xx_ - (x - xi), yy_ - (y - yi)) < 1.3] = 0.0      # wings only: the residual sits 8-40" off the star
            else:       # PSF / astrometric mismatch on a non-Gaia source (galaxy, faint star): shift + blur
                from scipy.ndimage import gaussian_filter
                d = rng.uniform(0.2, 0.8); a = rng.uniform(0, 2 * math.pi)
                S = S * (np.hypot(xx_ - (x - xi), yy_ - (y - yi)) < 4)
                R = gaussian_filter(shift(S, (d * math.sin(a), d * math.cos(a)), order=3, mode="nearest"), rng.uniform(0.0, 0.7)) - S
            pos_part = R[R > 0].sum()
            if pos_part <= 0:
                continue
            boost = rng.uniform(2.0, 8.0)          # ring-shaped residuals spread the flux: x2-8 to reach detectable S/N
            rec["boost"] = float(boost)
            st = R * (boost * rec["flux"] / pos_part)
            rec["shift_px"] = float(d)
            add_stamp(imgs[e], st, xi, yi)
        else:   # persistence
            from scipy.signal import fftconvolve
            st = fftconvolve(np.pad(T["stamp"], 3), gauss_kernel(rng.uniform(0.3, 0.6)), mode="same") * (rec["flux"] / T["flux"])
            add_stamp(imgs[e], st, int(round(x - T["dx"])), int(round(y - T["dy"])))
        f, er, _, ok = c.aper(x, y)
        rec["exp_snr"] = float(rec["flux"] / er) if ok and er > 0 else np.nan
    tag = f"S8_{gen}_{name[3:]}_r{rep}"
    new_exps = []
    for x_ in exps:
        p = os.path.join(SIMCUT, f"{tag}_E{x_['epoch']}.fits")
        e = x_["epoch"]; c = cuts[e]
        added = imgs[e] - c.img
        # photon noise of the injected signal: VARIANCE gains signal/g (g fitted on this exposure's real sources) and the
        # image gets the matching noise realisation (the pipeline's noise maps come from VARIANCE)
        k = var_per_signal(c)
        pos_add = np.clip(np.nan_to_num(added), 0, None)
        imgs[e] = imgs[e] + rng.normal(0, 1, added.shape) * np.sqrt(k * pos_add)
        with fits.open(x_["path"]) as h:
            h["IMAGE"].data = imgs[e].astype(np.float32)
            h["VARIANCE"].data = (c.var + k * pos_add).astype(np.float32)
            h.writeto(p, overwrite=True)
        new_exps.append(dict(x_, path=p))
    s2 = dict(spec, name=tag, exposures=new_exps, host=name)
    return (s2, inj), None


def var_per_signal(c):
    """d VARIANCE / d signal on this exposure (robust median over bright, unflagged pixels)."""
    img, var = c.img, c.var
    ok = np.isfinite(img) & np.isfinite(var) & ((c.flags & phot5.BAD) == 0)
    if ok.sum() < 100:
        return 0.0
    bg = np.median(img[ok]); vb = np.median(var[ok])
    sd = 1.4826 * np.median(np.abs(img[ok] - bg))
    hi = ok & (img - bg > 20 * sd)
    if hi.sum() < 10:
        return 0.0
    r = (var[hi] - vb) / (img[hi] - bg)
    return float(max(np.median(r), 0.0))


def step_vector(spec, ex, cut, rng):
    """native-pixel offset (dx, dy) from a star's position to its persistence ghost in exposure ex."""
    try:
        rows = sia5.sia(round(spec["ra"], 4), round(spec["dec"], 4))
    except Exception:
        rows = []
    pre, suf = ex["obs_id"].rsplit("_", 1)
    same = {r["obs_id"]: r for r in rows if r["band"] == ex["band"]}
    cur = same.get(ex["obs_id"])
    for a, b in ((f"{pre}_{int(suf) - 1}", ex["obs_id"]), (ex["obs_id"], f"{pre}_{int(suf) + 1}")):
        if a in same and b in same and cur is not None:
            ra0, de0 = same[a]["ra"], same[a]["dec"]; ra1, de1 = same[b]["ra"], same[b]["dec"]
            x0, y0 = cut.pix(ra0, de0); x1, y1 = cut.pix(ra1, de1)
            return float(x1[0] - x0[0]), float(y1[0] - y0[0])
    ang = rng.uniform(0, 2 * math.pi)
    return 115.0 * math.cos(ang), 115.0 * math.sin(ang)        # 11.8' step, unknown direction


def match_and_write(s2, inj, gen):
    import build5  # noqa: F401 (patches build3 output dirs from env)
    import build3
    msg = build3.build(s2)
    p = os.path.join(build3.OUT, f"{s2['name']}.npz")
    if not os.path.exists(p):
        return msg, None
    z = np.load(p)
    n = len(z["y"])
    host = np.load(os.path.join(t5.HERE, "astexam8", s2["host"] + ".npz"))
    natural = [i for i in range(n) if any(t5.sep(float(z["ra"][i]), float(z["dec"][i]), float(host["ra"][k]), float(host["dec"][k])) <= 6.0
                                          for k in range(len(host["y"])))]
    used = {}
    for j, rec in enumerate(inj):
        best = None
        for i in range(n):
            if i in natural:
                continue
            d = t5.sep(rec["ra"], rec["dec"], float(z["ra"][i]), float(z["dec"][i]))
            if d <= rec.get("match_r", 12.3) and (best is None or d < best[0]):
                best = (d, i)
        if best is not None and (best[1] not in used or used[best[1]][0] > best[0]):
            used[best[1]] = (best[0], j)
    if not used:
        return msg + " | 0 matched", 0
    idx = sorted(used)
    det = int(s2["band"][-1])
    D = {k: z[k] for k in z.files}
    R = {}
    for k, v in D.items():
        R[k] = v[idx] if (v.ndim >= 1 and len(v) == n and k not in ("epoch_mjd", "n_ast_in_field", "lam_um", "pair_feat_names")) else v
    recs = [inj[used[i][1]] for i in idx]
    m = len(idx)
    R["y"] = np.array([r["cls"] for r in recs], np.int8)
    R["src"] = np.array([SRC[(gen, r["cls"])] for r in recs], np.int8)
    R["inj_snr"] = np.array([r.get("exp_snr", np.nan) for r in recs], np.float32)
    R["extra"] = np.array([used[i][0] for i in idx], np.float32)
    R["vmag"] = np.array([r["v"] for r in recs], np.float32)
    R["rate_arcsec_per_hr"] = np.array([r["rate"] for r in recs], np.float32)
    R["ast_epoch"] = np.array([r["epoch"] if r["cls"] == 1 else -1 for r in recs], np.int8)
    R["ast_sep_arcsec"] = np.array([used[i][0] if recs[k]["cls"] == 1 else np.nan for k, i in enumerate(idx)], np.float32)
    R["designation"] = np.array([""] * m)
    R["inj_epoch"] = np.array([r["epoch"] for r in recs], np.int8)
    R["inj_flux"] = np.array([r["flux"] for r in recs], np.float32)
    R["sim_gen"] = np.array([gen] * m); R["sim_variant"] = np.array([r["variant"] for r in recs])
    R["mode"] = np.array(["single"] * m); R["detector"] = np.full(m, det, np.int8)
    R["host_field"] = np.array(s2["name"]); R["partner_asteroids_checked"] = np.array(True)
    R["n_injected"] = np.array([sum(1 for r in inj if r["cls"] == 1), sum(1 for r in inj if r["cls"] == 0)])
    np.savez_compressed(os.path.join(OUT, f"{s2['name']}.npz"), **R)
    json.dump([{k: (v if not isinstance(v, float) or np.isfinite(v) else None) for k, v in r.items()} for r in inj],
              open(os.path.join(OUT, f"{s2['name']}_inj.json"), "w"))
    return msg + f" | {m}/{len(inj)} matched", m


def job(a):
    name, gen, seed, rep = a
    try:
        tag = f"S8_{gen}_{name[3:]}_r{rep}"
        if os.path.exists(os.path.join(OUT, f"{tag}_inj.json")) or os.path.exists(os.path.join(SIMRAW, f"{tag}.npz")):
            return f"{tag}: exists"
        r, why = run_host(name, gen, seed, rep)
        if r is None:
            return f"{tag}: skipped ({why})"
        return match_and_write(*r, gen)[0]
    except Exception:
        return f"{name} {gen}: FAILED {traceback.format_exc()[-700:]}"


if __name__ == "__main__":
    os.environ["BUILD_OUT"] = SIMRAW
    os.environ["BUILD_FIELDS"] = SIMFLD
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 300
    hosts = host_list(n, seed=int(os.environ.get("HOST_SEED", "0")))
    gens = os.environ.get("GENS", "G1,G2,G3").split(",")
    reps = int(os.environ.get("REPS", "1"))
    jobs_ = [(h, g, 100000 * r + 1000 * i + k, r) for r in range(reps) for i, h in enumerate(hosts) for k, g in enumerate(gens)]
    print(len(jobs_), "sim runs", flush=True)
    with ProcessPoolExecutor(max_workers=int(os.environ.get("WORKERS", "3"))) as ex:
        for k, m in enumerate(ex.map(job, jobs_, chunksize=2)):
            print(k, m, flush=True)
