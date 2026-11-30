"""
Star-anchored "real" examples: real astronomy happens ON stars.

The first model learned "a star underneath = bogus" because planted real
sources sat on empty sky while bogus residuals sit on stars.  Here every real
example is made from an actual catalogued star, using its OWN image (true PSF,
saturation, crowding):

  star_var     real  brightening / fading: epoch B's star scaled by (1 + delta)
  star_move    real  mover: epoch B's star image moved 1-6 px
  star_var_n   real  the same star brightening/fading in a null pair (so null-type
                     images also contain real examples on stars)

delta is chosen so the change spans matched-filter SNR 3-80.  Stars that
already have a detection within 4 px in the unmodified pair are skipped
(ambiguous).  Writes ./data_star/<field>.npz (src 11, 12, 13).
"""
import math
import os
import time
import traceback

import numpy as np
from scipy.ndimage import shift as nd_shift

import build_dataset as B
import build_cross as X
from build_dataset import harness, injection, config, SIGMA

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data_star2")
B.SRC_CODE.update({"star_var": 14, "star_move": 15, "star_var_n": 16})
RS = 6                       # star patch radius (px on the 3" grid)


def star_pixels(field, ctx, valid, existing, gmin=6.0, gmax=17.0, max_n=400):
    """Catalogued Gaia stars inside the valid area, away from detections."""
    wcs = field["wcs"]
    out = []
    for s in (field["catalogs"].get("gaia") or []):
        g = s.get("gmag")
        if g is None or not (gmin <= g <= gmax):
            continue
        try:
            x, y = (float(v) for v in wcs.world_to_pixel_values(s["ra"], s["dec"]))
        except Exception:
            continue
        yi, xi = int(round(y)), int(round(x))
        if not (RS + 2 <= yi < valid.shape[0] - RS - 2 and RS + 2 <= xi < valid.shape[1] - RS - 2):
            continue
        if not valid[yi, xi]:
            continue
        if any(math.hypot(yi - p[0], xi - p[1]) <= 4 for p in existing):
            continue
        out.append((yi, xi, g))
    return out[:max_n]


def star_patch(img, y, x):
    """The star's own pixels minus the local background, and the window."""
    y0, y1, x0, x1 = y - RS, y + RS + 1, x - RS, x + RS + 1
    win = np.nan_to_num(img[y0:y1, x0:x1].astype(float))
    yy, xx = np.mgrid[-RS:RS + 1, -RS:RS + 1]
    r = np.hypot(yy, xx)
    ann = win[(r >= RS - 1.5)]
    bg = float(np.median(ann)) if ann.size else 0.0
    star = np.where(r <= RS - 1.5, win - bg, 0.0)
    star = np.clip(star, 0.0, None)
    return star, (y0, y1, x0, x1)


def matched_snr(star, stamp, n_mf):
    """Matched-filter SNR of the star's own flux (for choosing delta)."""
    k = float(np.sqrt((stamp ** 2).sum()))
    return float(star.sum()) * k / max(n_mf * k, 1e-12) if n_mf > 0 else 0.0


def run(field, ctx, sink, rng, kinds, src_var, src_move, n_runs=30, per_image=6):
    ea, eb = ctx["epoch_order"]
    a0, b0 = ctx["stacks"][ea], ctx["stacks"][eb]
    nm = ctx["noise_maps"]
    valid = harness.valid_mask([nm[ea], nm[eb]], ctx["excluded"], margin=config.EVAL_EDGE_MARGIN_PX)
    if not valid.any():
        return
    existing = [harness.detection_position(d) for d in ctx["detections"] if harness.detection_position(d)]
    stars = star_pixels(field, ctx, valid, existing)
    if not stars:
        return
    psf = ctx["psf"]
    stamp = psf["stamp"]
    n_mf = injection.matched_filter_noise(b0, stamp, valid)
    s1, s2 = harness.scalar_noise(nm[ea]), harness.scalar_noise(nm[eb])
    dt = max(ctx.get("dt_years") or 0.5, 0.5)
    for kind_cat in kinds:
        for _ in range(n_runs):
            idx = rng.permutation(len(stars))
            chosen = []
            for i in idx:                                    # well separated stars
                y, x, g = stars[i]
                if all(math.hypot(y - c[0], x - c[1]) > config.EVAL_INJECT_MIN_SEP_PX for c in chosen):
                    chosen.append((y, x, g))
                if len(chosen) >= per_image:
                    break
            if not chosen:
                break
            b = np.nan_to_num(b0.astype(float)).copy()
            truth = []
            for (y, x, g) in chosen:
                star, (y0, y1, x0, x1) = star_patch(b0, y, x)
                total = matched_snr(star, stamp, n_mf)
                if total <= 0:
                    continue
                target = float(np.exp(rng.uniform(np.log(3), np.log(80))))
                if kind_cat == "mover":
                    step = rng.uniform(1.0, 6.0)
                    ang = rng.uniform(0, 2 * np.pi)
                    dy, dx = step * np.sin(ang), step * np.cos(ang)
                    pad = int(math.ceil(step)) + 1
                    big = np.zeros((2 * (RS + pad) + 1,) * 2)
                    big[pad:pad + 2 * RS + 1, pad:pad + 2 * RS + 1] = star
                    moved = nd_shift(big, (dy, dx), order=3, mode="constant")
                    Y0, X0 = y - RS - pad, x - RS - pad
                    if Y0 < 0 or X0 < 0 or Y0 + big.shape[0] > b.shape[0] or X0 + big.shape[1] > b.shape[1]:
                        continue
                    b[y0:y1, x0:x1] -= star
                    b[Y0:Y0 + big.shape[0], X0:X0 + big.shape[1]] += moved
                    truth.append(("dipole", y + dy, x + dx, total, step * config.PIXSCALE_ARCSEC / dt))
                else:
                    # REALISTIC variable-star amplitudes, independent of how
                    # bright the star is: 3 % .. +200 % (brighter) or
                    # 3 % .. -80 % (fainter) -- Miras and irregulars swing by
                    # tens of percent; v3 only used 1-5 % on bright stars
                    sign = 1.0 if kind_cat == "brightening" else -1.0
                    hi = 2.0 if sign > 0 else 0.8
                    delta = float(np.exp(rng.uniform(np.log(0.03), np.log(hi))))
                    b[y0:y1, x0:x1] += sign * delta * star
                    truth.append(("monopole" if sign > 0 else "monopole_negative", y, x,
                                  delta * total, sign * delta))
            if not truth:
                continue
            D, S = harness.subtract(a0, b, s1, s2, psf)
            dets = harness.detect(S, dt, SIGMA, config.PIXSCALE_ARCSEC)
            ictx = dict(ctx, stacks={ea: a0, eb: b}, D=D, S=S, detections=dets,
                        raw_detections=dets, _ml_cache={})
            used = set()
            for kind, ty, tx, snr, extra in truth:
                # any NEW detection within 2.5 px of the changed star was caused
                # by the change (stars with a detection nearby beforehand were
                # skipped), whatever shape the detector gave it
                m, best = None, 2.5
                for j, dd in enumerate(dets):
                    pp = harness.detection_position(dd)
                    if pp is None or j in used:
                        continue
                    dist = math.hypot(pp[0] - ty, pp[1] - tx)
                    if kind == "dipole" and dd.get("pos_minus") is not None:
                        dist = min(dist, math.hypot(dd["pos_minus"][0] - ty, dd["pos_minus"][1] - tx))
                    if dist <= best:
                        m, best, mj = dd, dist, j
                if m is not None:
                    used.add(mj)
                    src = src_move if kind == "dipole" else src_var
                    sink.add(dict(m, epochs=(ea, eb)), ictx, a0, b, D, S, 1, src, snr, extra)


def build_field(target, seed):
    t0 = time.time()
    rng = np.random.default_rng(seed)
    field = harness.load_field(os.path.join(B.REPO, "data_cache"), target)
    sink = B.Sink(target)
    deep = B.deep_ctx(field, rng)
    if deep is not None:
        run(field, deep, sink, rng, ("brightening", "fading", "mover"), "star_var", "star_move")
    for ctx in X.null_pairs(field, rng):
        run(field, ctx, sink, rng, ("brightening", "fading"), "star_var_n", "star_var_n", n_runs=15)
    B.OUT = OUT
    n = sink.save()
    src = np.array(sink.src)
    counts = {k: int((src == v).sum()) for k, v in B.SRC_CODE.items() if (src == v).any()}
    return f"{target}: {n} {counts} [{time.time() - t0:.0f}s]"


def main():
    from concurrent.futures import ProcessPoolExecutor, as_completed
    names = harness.list_fields(os.path.join(B.REPO, "data_cache"))
    names = [n if isinstance(n, str) else n.get("target") for n in names]
    os.makedirs(OUT, exist_ok=True)
    todo = [n for n in names if not os.path.exists(os.path.join(OUT, f"{n}.npz"))]
    with ProcessPoolExecutor(max_workers=int(os.environ.get("WORKERS", "4"))) as pool:
        futs = {pool.submit(build_field, n, 19000 + i): n for i, n in enumerate(todo)}
        for fut in as_completed(futs):
            try:
                print(fut.result(), flush=True)
            except Exception:
                print(f"{futs[fut]}: FAILED\n{traceback.format_exc()}", flush=True)


if __name__ == "__main__":
    main()
