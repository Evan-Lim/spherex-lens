"""S4 (audit22 P21/P23): ATLAS verdict for every SPHEREx change label (and the steady control stars).

ATLAS forced photometry is measured on difference images: uJy is the star's flux minus its flux in the ATLAS reference,
so (mean uJy near visit B) - (mean uJy near visit A) is the star's own flux change between the two SPHEREx visits.
Per (star, visit pair), per filter (o first, else c):
  points within WIN days of each visit's mean MJD, err flag 0, 4-sigma clipped; mean and error of the mean
  (error = max(formal, scatter / sqrt(n)))
  d = B - A, z = d / sigma_d, frac = d / F_star (F_star from Gaia G as an AB-like flux; rough)
Verdict:
  confirmed     |z| >= 3 and |frac| >= 0.05 and the same direction as SPHEREx (when SPHEREx's direction is known)
  contradicted  |z| < 2 and sigma_frac <= 0.03  (ATLAS would have seen a 10% change and saw none)
  opposite      |z| >= 3, |frac| >= 0.05, opposite direction (kept apart: optical vs infrared phase lags exist)
  unclear       anything else (too few points, noisy, saturated G < 12.5)
Output: atlas22/verdicts.json {key: {kind, pairs: [{patch, pair, verdict, z, frac, n_a, n_b, filt}], best}}
and a summary per target kind, including how often a STEADY control star gets "confirmed" (the method's false rate)."""
import glob, json, os
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
A = os.path.join(HERE, "atlas22")
WIN, MIN_N = 7.0, 3
# Stricter "confirmed" rule (29 Nov 2026), tuned ONLY on the 300 steady check stars: the first rule (|z| >= 3, |frac| >= 0.05)
# "confirmed" 6.3% of steady check pairs; |z| >= 4 and |frac| >= 0.20 confirms 1.7% (target <= 5%), catalogued changes 57%.
Z_CONF, F_CONF = float(os.environ.get("ATLAS_Z", 4.0)), float(os.environ.get("ATLAS_F", 0.20))


def read(fn):
    rows = []
    for l in open(fn, encoding="utf-8"):
        if l.startswith("#") or not l.strip():
            continue
        p = l.split()
        try:
            rows.append((float(p[0]), float(p[3]), float(p[4]), p[5], int(p[6])))
        except (ValueError, IndexError):
            continue
    return rows


def window(rows, t, filt):
    x = np.array([(u, du) for m, u, du, f, e in rows if f == filt and e == 0 and abs(m - t) <= WIN and du > 0], float)
    if len(x) < MIN_N:
        return None
    for _ in range(3):
        med = np.median(x[:, 0]); mad = 1.4826 * np.median(np.abs(x[:, 0] - med)) + 1e-9
        k = np.abs(x[:, 0] - med) <= 4 * max(mad, np.median(x[:, 1]))
        if k.all() or k.sum() < MIN_N:
            break
        x = x[k]
    w = 1 / x[:, 1] ** 2
    mu = float((w * x[:, 0]).sum() / w.sum())
    err = max(float(np.sqrt(1 / w.sum())), float(np.std(x[:, 0]) / np.sqrt(len(x))))
    return mu, err, len(x)


def gflux(g):
    return 3631e6 * 10 ** (-0.4 * g)                       # uJy


def main():
    T = json.load(open(os.path.join(A, "targets.json")))
    gmag = {}
    for f in glob.glob(os.path.join(HERE, "out", "a21_*.json")):
        for r in json.load(open(f))["rows"]:
            if r.get("star_uid") and r.get("gmag"):
                gmag[r["star_uid"].replace(":", "_")] = r["gmag"]
    for f in [os.path.join(HERE, "out", "extra_uncat.json")]:
        if os.path.exists(f):
            for r in json.load(open(f)):
                if r.get("gmag"):
                    gmag[r["star_uid"].replace(":", "_")] = r["gmag"]
    gcache = {}

    def gaia_g(patch, ra, dec):
        """Gaia G of the nearest Gaia star within 2" (uncatalogued stars carry no gmag in their rows)."""
        if patch not in gcache:
            fn = os.path.join(HERE, "catalogs", f"{patch}.json")
            if not os.path.exists(fn):
                fn = os.path.join(r"C:/Users/User/spherex-ml/v17/track2/catalogs", f"{patch}.json")
            G = [g for g in (json.load(open(fn)).get("repo") or {}).get("gaia") or [] if g.get("gmag") is not None] \
                if os.path.exists(fn) else []
            gcache[patch] = (np.array([g["ra"] for g in G], float), np.array([g["dec"] for g in G], float),
                             np.array([g["gmag"] for g in G], float))
        gr, gd, gm = gcache[patch]
        if not len(gr):
            return None
        sep = np.hypot(((gr - ra + 180) % 360 - 180) * np.cos(np.radians(dec)), gd - dec) * 3600
        j = int(np.argmin(sep))
        return float(gm[j]) if sep[j] <= 2.0 else None

    V = {}
    for key, t in T.items():
        fn = os.path.join(A, "raw", f"{key}.txt")
        if not os.path.exists(fn):
            continue
        rows = read(fn); g = gmag.get(key)
        if g is None and t["pairs"]:
            g = gaia_g(t["pairs"][0][0], t["ra"], t["dec"])
        out = []
        for patch, pair, tA, tB, fc in t["pairs"]:
            best = None
            for filt in ("o", "c"):
                a, b = window(rows, tA, filt), window(rows, tB, filt)
                if a and b:
                    best = (filt, a, b); break
            if best is None:
                out.append(dict(patch=patch, pair=pair, verdict="unclear", why="few ATLAS points")); continue
            filt, (ma, ea, na), (mb, eb, nb) = best
            d = mb - ma; sd = float(np.hypot(ea, eb)); z = d / sd if sd > 0 else 0.0
            F = gflux(g) if g else np.nan
            frac, sfrac = (d / F, sd / F) if np.isfinite(F) and F > 0 else (np.nan, np.nan)
            if g is not None and g < 12.5:
                v = "unclear"; why = "saturated in ATLAS"
            elif abs(z) >= Z_CONF and np.isfinite(frac) and abs(frac) >= F_CONF:
                same = fc is None or np.sign(fc) == np.sign(d)
                v = "confirmed" if same else "opposite"; why = ""
            elif abs(z) < 2 and np.isfinite(sfrac) and sfrac <= 0.03:
                v = "contradicted"; why = ""
            else:
                v = "unclear"; why = "noisy"
            out.append(dict(patch=patch, pair=pair, verdict=v, why=why, z=round(float(z), 2),
                            frac=None if not np.isfinite(frac) else round(float(frac), 3), n_a=na, n_b=nb, filt=filt))
        order = ("confirmed", "opposite", "contradicted", "unclear")
        V[key] = dict(kind=t["kind"], gmag=g, pairs=out, best=min((p["verdict"] for p in out), key=order.index) if out else "unclear")
    json.dump(V, open(os.path.join(A, "verdicts.json"), "w"), indent=0)
    S = {}
    for k in ("changed", "uncat", "quiet", "control"):
        P = [p for v in V.values() if v["kind"] == k for p in v["pairs"]]
        S[k] = dict(stars=sum(v["kind"] == k for v in V.values()), pairs=len(P),
                    **{x: sum(p["verdict"] == x for p in P) for x in ("confirmed", "contradicted", "opposite", "unclear")})
    print(json.dumps(S, indent=1))
    json.dump(S, open(os.path.join(A, "summary.json"), "w"), indent=1)


if __name__ == "__main__":
    main()
