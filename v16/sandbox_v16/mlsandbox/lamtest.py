import glob, json, os, re, itertools, numpy as np
import xml.etree.ElementTree as ET
from astropy.io import fits
from astropy.wcs import WCS
import specphot as SP
ra0, de0 = 270.9042, -30.0353
root = ET.parse("../sia_0.001.xml").getroot(); ns = lambda e: e.tag.split('}')[-1]
names = [f.get("name") for f in root.iter() if ns(f) == "FIELD"]
rows = [dict(zip(names, [(td.text or "") for td in tr if ns(td) == "TD"])) for tr in (e for e in root.iter() if ns(e) == "TR")]
truth, polys, tables = [], [], {}
for r in rows:
    fn = os.path.basename(r["access_url"].split("?")[0]).replace(".fits", "_cut.fits"); p = os.path.join("fullcache/Baades_Window", fn)
    if not os.path.exists(p): continue
    h = fits.open(p); H = h["IMAGE"].header; det = int(H["DETECTOR"])
    w = WCS(H); x, y = w.world_to_pixel_values(ra0, de0)
    dx, dy = x + 1 - H["CRPIX1W"], y + 1 - H["CRPIX2W"]       # 1-based detector pixel
    lam = float(WCS(H, fobj=h, key="W").pixel_to_world_values(float(x), float(y))[0])
    t = h["WCS-WAVE"].data; tb = (t["X"][0], t["Y"][0], t["VALUES"][0])
    if det not in tables: tables[det] = tb
    elif tables[det][2].shape != tb[2].shape or not np.allclose(tables[det][2], tb[2]): print("TABLE DIFFERS for detector", det, os.path.basename(p))
    v = [float(q) for q in re.findall(r"[-+]?\d+\.?\d*", r["s_region"])]
    polys.append(np.array(v[:8]).reshape(4, 2)); truth.append((det, dx, dy, lam))
print("rows", len(truth), "detector-pixel range x", min(t[1] for t in truth), max(t[1] for t in truth))
def tab_lam(det, X, Y):
    xs, ys, V = tables[det]; lam = np.asarray(V)[:, :, 0]
    from scipy.interpolate import RegularGridInterpolator
    return float(RegularGridInterpolator((ys, xs), lam, bounds_error=False, fill_value=None)([Y, X])[0])
# check table vs truth using exact detector pixel
err = [abs(np.log(tab_lam(d, X, Y) / l)) for d, X, Y, l in truth]
print("table at exact pixel: median |dlnlam|", np.median(err), "max", np.max(err))
def inv_bilinear(P, ra, de):
    c = P.mean(0); cd = np.cos(np.radians(c[1]))
    Q = np.c_[((P[:, 0] - c[0] + 180) % 360 - 180) * cd, P[:, 1] - c[1]]; q = np.array([((ra - c[0] + 180) % 360 - 180) * cd, de - c[1]])
    u, v = 0.5, 0.5
    for _ in range(30):
        f = (1-u)*(1-v)*Q[0] + u*(1-v)*Q[1] + u*v*Q[2] + (1-u)*v*Q[3] - q
        du = -(1-v)*Q[0] + (1-v)*Q[1] + v*Q[2] - v*Q[3]; dv = -(1-u)*Q[0] - u*Q[1] + u*Q[2] + (1-u)*Q[3]
        J = np.c_[du, dv]; s = np.linalg.solve(J, f); u -= s[0]; v -= s[1]
    return u, v
best = None
for perm in itertools.permutations(range(4)):
    for flip in (False, True):
        e = []
        for (d, X, Y, l), P in zip(truth, polys):
            u, v = inv_bilinear(P[list(perm)], ra0, de0)
            if flip: u, v = v, u
            e.append(abs(np.log(tab_lam(d, 1 + u * 2039, 1 + v * 2039) / l)))
        m = np.median(e)
        if best is None or m < best[0]: best = (m, perm, flip, np.percentile(e, 95), np.max(e))
print("best corner order", best[1], "swap", best[2], "median |dlnlam|", round(best[0], 5), "95%", round(best[3], 5), "max", round(best[4], 5))
json.dump({str(k): [v[0].tolist(), v[1].tolist(), v[2].tolist()] for k, v in tables.items()}, open("../lvf_tables.json", "w"))
