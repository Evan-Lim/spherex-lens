"""
Sandbox dataset builder for the SPHEREx-Lens real/bogus model.

Reads the repository's code and data_cache READ-ONLY and writes one .npz per
field into ./data/.  Every example = the 22 production features + a 4-layer
21x21 stamp (epoch A, epoch B, difference D, significance S), with a label and
where the label came from.

Sources
  inj        real   sources planted into the production-like deep-pair co-adds
                    (mover / brightening / fading, log-uniform empirical SNR
                    3-80, movers 2-30"/yr, anywhere on valid pixels)
  null_fld   bogus  production-like null: each epoch split into two halves
                    across ALL bands, co-added like production, subtracted
  fakemove   bogus  the same null pairs with half B shifted by 0.15-1.0 px
                    (misregistration -> bogus dipoles at stars)
  null_band  bogus  the old single-band half-split null (for comparison)
  sky_*      real   deep-pair detections matching Gaia high-PM stars / VSX
                    variables (answer key) -- TEST ONLY
  prod       -1     every other deep-pair detection (unlabelled; analysis)
"""
import math
import os
import sys
import time
import traceback

REPO = r"C:\Users\User\spherex-lens"
os.environ.setdefault("SPHEREX_SNAPSHOT_READS", "false")
os.environ.setdefault("SPHEREX_ML_FEATURE_CACHE", "0")
os.environ.setdefault("SPHEREX_ARCHIVE_CACHE", "false")
os.environ.setdefault("SPHEREX_CACHE", os.path.join(REPO, "data_cache"))
sys.path.insert(0, REPO)

import numpy as np
from scipy.ndimage import shift as nd_shift

import config
from spherexlens.eval import harness, injection, answer_key
from spherexlens.ml.features import extract_features, FEATURE_NAMES

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
R = 10                                       # stamp half size -> 21x21
SIGMA = float(config.DETECTION_SIGMA)
KIND_CODE = {"dipole": 0, "monopole": 1, "monopole_negative": 2}
SRC_CODE = {"inj": 0, "null_fld": 1, "fakemove": 2, "null_band": 3,
            "sky_mover": 4, "sky_variable": 5, "prod": 6, "inj_wrongkind": 7}


def _stamp2(arr, y, x):
    out = np.zeros((2 * R + 1, 2 * R + 1), np.float32)
    ny, nx = arr.shape
    y0, x0 = y - R, x - R
    ys, xs = max(0, y0), max(0, x0)
    ye, xe = min(ny, y + R + 1), min(nx, x + R + 1)
    if ye > ys and xe > xs:
        out[ys - y0:ye - y0, xs - x0:xe - x0] = np.nan_to_num(arr[ys:ye, xs:xe])
    return out


def make_stamp(a, b, D, S, na, nb, sd, y, x):
    """4 x 21 x 21, each layer in noise units, asinh-compressed."""
    layers = [_stamp2(a, y, x) / na, _stamp2(b, y, x) / nb,
              _stamp2(D, y, x) / sd, _stamp2(S, y, x)]
    return np.arcsinh(np.stack(layers) / 3.0).astype(np.float16)


def robust(v):
    v = np.asarray(v, float)
    v = v[np.isfinite(v)]
    if v.size < 10:
        return 1.0
    s = 1.4826 * np.median(np.abs(v - np.median(v)))
    return float(s) if s > 0 else 1.0


class Sink:
    def __init__(self, field):
        self.field = field
        self.X, self.ST, self.y, self.kind, self.src, self.snr, self.extra = [], [], [], [], [], [], []

    def add(self, det, ctx, a, b, D, S, label, src, inj_snr=np.nan, extra=0.0):
        pos = harness.detection_position(det)
        if pos is None:
            return
        y, x = int(pos[0]), int(pos[1])
        try:
            f = extract_features(det, ctx)
        except Exception:
            return
        self.X.append([float(f.get(n, np.nan)) if f.get(n) is not None else np.nan
                       for n in FEATURE_NAMES])
        ea, eb = ctx["epoch_order"]
        na = harness.scalar_noise(ctx["noise_maps"][ea])
        nb = harness.scalar_noise(ctx["noise_maps"][eb])
        self.ST.append(make_stamp(a, b, D, S, na, nb, robust(D), y, x))
        self.y.append(label)
        self.kind.append(KIND_CODE.get(det.get("kind"), 3))
        self.src.append(SRC_CODE[src])
        self.snr.append(inj_snr)
        self.extra.append(extra)

    def save(self):
        os.makedirs(OUT, exist_ok=True)
        n = len(self.y)
        np.savez_compressed(
            os.path.join(OUT, f"{self.field}.npz"),
            X=np.array(self.X, np.float32).reshape(n, len(FEATURE_NAMES)),
            stamps=np.array(self.ST, np.float16).reshape(n, 4, 2 * R + 1, 2 * R + 1),
            y=np.array(self.y, np.int8), kind=np.array(self.kind, np.int8),
            src=np.array(self.src, np.int8), inj_snr=np.array(self.snr, np.float32),
            extra=np.array(self.extra, np.float32))
        return n


def deep_ctx(field, rng):
    ea, eb = harness.deep_pair(field)
    return harness.run_pair(field, ea, eb, sigma=SIGMA, rng=rng)


def injections(field, ctx, sink, rng, runs_per_cat=40, per_image=6):
    ea, eb = ctx["epoch_order"]
    a0, b0 = ctx["stacks"][ea], ctx["stacks"][eb]
    nm = ctx["noise_maps"]
    valid = harness.valid_mask([nm[ea], nm[eb]], ctx["excluded"], margin=config.EVAL_EDGE_MARGIN_PX)
    psf = ctx["psf"]
    stamp = psf["stamp"]
    per_epoch = list((psf.get("stamps") or {}).values())
    st1, st2 = (per_epoch[0], per_epoch[-1]) if len(per_epoch) >= 2 else (stamp, stamp)
    k = float(np.sqrt((stamp ** 2).sum()))
    n1 = injection.matched_filter_noise(a0, st1, valid) / k
    n2 = injection.matched_filter_noise(b0, st2, valid) / k
    s1, s2 = harness.scalar_noise(nm[ea]), harness.scalar_noise(nm[eb])
    avoid = [harness.detection_position(d) for d in ctx["detections"]
             if harness.detection_position(d)]
    for cat in ("mover", "brightening", "fading"):
        for _ in range(runs_per_cat):
            pos = injection.pick_positions(valid, per_image, rng, config.EVAL_INJECT_MIN_SEP_PX, avoid)
            if not pos:
                break
            srcs = []
            for (x, y) in pos:
                snr = float(np.exp(rng.uniform(np.log(3), np.log(80))))
                mu = float(rng.uniform(2, 30))
                srcs += injection.make_sources(cat, snr, mu, [(x, y)], rng, ctx["dt_years"],
                                               config.PIXSCALE_ARCSEC)
            a, b = injection.inject_pair(a0, b0, srcs, st1, n1, n2, "psf", st2)
            D, S = harness.subtract(a, b, s1, s2, psf)
            dets = harness.detect(S, ctx["dt_years"], SIGMA, config.PIXSCALE_ARCSEC)
            ictx = dict(ctx, stacks={ea: a, eb: b}, D=D, S=S, detections=dets,
                        raw_detections=dets, _ml_cache={})
            for s in srcs:
                m = injection.match_detection(dets, s["x2"], s["y2"], injection.EXPECTED_KIND[cat])
                if m is not None:
                    m = dict(m, epochs=(ea, eb))
                    sink.add(m, ictx, a, b, D, S, 1, "inj", s["snr"], s.get("mu", 0.0))
                    continue
                # a real change found with the wrong shape is still real
                for d in dets:
                    p = harness.detection_position(d)
                    if p and math.hypot(p[1] - s["x2"], p[0] - s["y2"]) <= 1.5:
                        sink.add(dict(d, epochs=(ea, eb)), ictx, a, b, D, S, 1,
                                 "inj_wrongkind", s["snr"], s.get("mu", 0.0))
                        break


def field_nulls(field, sink, rng, n_shifts=6):
    """Production-like null pairs per epoch (+ shifted copies = fake movers)."""
    by_epoch = {}
    for x in field["exposures"]:
        by_epoch.setdefault(x["epoch"], {}).setdefault(x["band"], []).append(x)
    for ep, bands in by_epoch.items():
        if not all(len(v) >= 2 for v in bands.values()):
            continue
        half_a, half_b = [], []
        for band, exps in bands.items():
            perm = rng.permutation(len(exps))
            half_a.append(exps[perm[0]])
            half_b.append(exps[perm[1]])
        try:
            stacks, noise_maps, excluded, n_bands, extras = harness.coadd(field, {0: half_a, 1: half_b})
        except Exception:
            continue
        psf = harness.psf_from_extras(extras, [0, 1], [x["path"] for x in half_a + half_b],
                                      field["pixscale"])
        s1, s2 = harness.scalar_noise(noise_maps[0]), harness.scalar_noise(noise_maps[1])
        if not (np.isfinite(s1) and np.isfinite(s2)):
            continue
        valid = harness.valid_mask([noise_maps[0], noise_maps[1]], excluded,
                                   margin=config.EVAL_EDGE_MARGIN_PX // 2)
        for j in range(n_shifts + 1):
            a = stacks[0]
            b = stacks[1]
            src = "null_fld"
            extra = 0.0
            if j > 0:
                amp = rng.uniform(0.15, 1.0)
                ang = rng.uniform(0, 2 * np.pi)
                b = nd_shift(np.nan_to_num(stacks[1]), (amp * np.sin(ang), amp * np.cos(ang)),
                             order=3, mode="nearest")
                src, extra = "fakemove", amp
            D, S = harness.subtract(a, b, s1, s2, psf)
            dets = harness.detect(S, 0.5, SIGMA, config.PIXSCALE_ARCSEC)
            ctx = harness.make_ctx(field, {0: a, 1: b}, noise_maps, excluded, n_bands, 0, 1,
                                   D, S, dets, psf, epoch_mjd={0: None, 1: None}, extras=extras)
            for d in dets:
                p = harness.detection_position(d)
                if p is None or not valid[int(p[0]), int(p[1])]:
                    continue
                sink.add(dict(d, epochs=(0, 1)), ctx, a, b, D, S, 0, src, np.nan, extra)


def band_nulls(field, sink, rng):
    from spherexlens.eval import null_test

    def on_real(r, key):
        ctx = r["ctx"]
        a, b = ctx["stacks"][0], ctx["stacks"][1]
        for d in r["detections"]:
            sink.add(d, ctx, a, b, ctx["D"], ctx["S"], 0, "null_band")
    null_test.run_null_test(field, n_splits=2, sigma=SIGMA, seed=int(rng.integers(1e9)),
                            on_realisation=on_real)


def sky_and_prod(field, ctx, sink):
    ea, eb = ctx["epoch_order"]
    nm = ctx["noise_maps"]
    valid = harness.valid_mask([nm[ea], nm[eb]], ctx["excluded"], margin=config.EVAL_EDGE_MARGIN_PX)
    key = answer_key.build_answer_key(field["catalogs"], field["epoch_mjd"].get(ea),
                                      field["epoch_mjd"].get(eb), field["wcs"],
                                      field["npix"], valid)
    answer_key.score(key, ctx["detections"])
    matched = {}
    for o in key:
        if o.get("_match") is not None:
            matched[id(o["_match"])] = "sky_mover" if "pm" in o["class"] or "mover" in o["class"] \
                else "sky_variable"
    a, b = ctx["stacks"][ea], ctx["stacks"][eb]
    for d in ctx["detections"]:
        src = matched.get(id(d), "prod")
        sink.add(d, ctx, a, b, ctx["D"], ctx["S"], 1 if src != "prod" else -1, src)


def build_field(target, seed):
    t0 = time.time()
    rng = np.random.default_rng(seed)
    field = harness.load_field(os.path.join(REPO, "data_cache"), target)
    sink = Sink(target)
    ctx = deep_ctx(field, rng)
    if ctx is not None:
        injections(field, ctx, sink, rng)
        sky_and_prod(field, ctx, sink)
    field_nulls(field, sink, rng)
    band_nulls(field, sink, rng)
    n = sink.save()
    src = np.array(sink.src)
    counts = {k: int((src == v).sum()) for k, v in SRC_CODE.items() if (src == v).any()}
    return f"{target}: {n} examples {counts} [{time.time() - t0:.0f}s]"


def main():
    from concurrent.futures import ProcessPoolExecutor, as_completed
    fields = [f for f in harness.list_fields(os.path.join(REPO, "data_cache"))]
    names = [f if isinstance(f, str) else f.get("target", f) for f in fields]
    todo = [n for n in names if not os.path.exists(os.path.join(OUT, f"{n}.npz"))]
    print(f"{len(names)} fields, {len(todo)} to build", flush=True)
    with ProcessPoolExecutor(max_workers=int(os.environ.get("WORKERS", "5"))) as pool:
        futs = {pool.submit(build_field, n, 1000 + i): n for i, n in enumerate(todo)}
        for fut in as_completed(futs):
            try:
                print(fut.result(), flush=True)
            except Exception:
                print(f"{futs[fut]}: FAILED\n{traceback.format_exc()}", flush=True)


if __name__ == "__main__":
    main()


if os.environ.get("CTXFEAT") == "1":
    import ctxpatch  # noqa: E402,F401
