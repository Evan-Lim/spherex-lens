"""Download the new v19 fields (fields21.json) from NASA's public SPHEREx copy on AWS S3.

Per field:
  1. IRSA SIA point query, DR1 + QR3 (cached in sia/)
  2. visits as Track 4 builds them (gaps > 20 d; a visit spanning > 40 d -- continuous coverage near the ecliptic
     poles -- cut into 30-day windows); visits with < 15 exposures dropped; at most MAX_WINDOWS windows, spread in time
  3. each exposure's FITS header only (~40 kB range read) -> detector + wavelength at the field centre (repo LVF tables)
  4. per detector one reference wavelength (minimising the worst visit's mismatch), then per visit the PER_SLOT
     exposures closest to it: 6 (the website keeps 2; 6 keeps the labels' photometry precise at ~1/3 of the bytes)
  5. 0.16 deg cut-outs (IMAGE, FLAGS, VARIANCE, WCS-WAVE) by HTTP range requests (track4/scripts/s3cut.py)
Writes cache/<field>/rows.json in Track 4's format (so build4/a4 code reads it unchanged).
usage: dl21.py [field ...]
"""
import json, os, re, sys, time, threading
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, as_completed
import numpy as np, requests
from astropy.io import fits
from astropy.wcs import WCS

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, r"C:/Users/User/spherex-ml/v18/track4/scripts")
import s3cut                                   # noqa: E402
LVF = json.load(open(r"C:/Users/User/spherex-lens/spherexlens/ingest/lvf_tables.json"))
NS = "{http://www.ivoa.net/xml/VOTable/v1.3}"
SIA, CACHE = os.path.join(HERE, "sia"), os.path.join(HERE, "cache")
GAP_D, MAXSPAN, WIN, MIN_VISIT = 20.0, 40.0, 30.0, 15
PER_SLOT = 6
MAX_WINDOWS = 8
SIZE = 0.16
ROWPOOL = ThreadPoolExecutor(48)
LOCK = threading.Lock()


def lvf_table(det):
    """Same as spherexlens.ingest.lvf._tables (x grid, y grid, lambda[y, x] in um)."""
    v = LVF[str(det)]
    return np.asarray(v[0], float), np.asarray(v[1], float), np.asarray(v[2], float)[..., 0]


def sia(name, ra, dec, coll):
    fn = os.path.join(SIA, f"{name}_{coll}.xml")
    if not os.path.exists(fn):
        for k in range(8):
            try:
                r = requests.get("https://irsa.ipac.caltech.edu/SIA", params={"POS": f"CIRCLE {ra} {dec} 0.001", "COLLECTION": coll},
                                 timeout=(15, 200))
                r.raise_for_status(); open(fn, "wb").write(r.content); break
            except Exception as e:
                print(name, coll, "sia retry", k, type(e).__name__, flush=True); time.sleep(10 * (k + 1))
        else:
            raise RuntimeError(f"SIA failed {name} {coll}")
    root = ET.parse(fn).getroot()
    f = [x.get("name") for x in root.iter(NS + "FIELD")]
    rows = [dict(zip(f, [(td.text or "").strip() for td in tr.findall(NS + "TD")])) for tr in root.iter(NS + "TR")]
    return [r for r in rows if r.get("dataproduct_type") == "image" and r.get("access_url", "").endswith(".fits")]


def visits(rows):
    """Track 4 rule on SIA t_min: gap visits, long ones cut into 30-day windows (small tails merge back)."""
    rows = sorted(rows, key=lambda r: r["t"])
    g, last = -1, None
    for r in rows:
        if last is None or r["t"] - last > GAP_D:
            g += 1
        r["g"] = g; last = r["t"]
    v = -1
    for gv in range(g + 1):
        E = [r for r in rows if r["g"] == gv]
        if E[-1]["t"] - E[0]["t"] <= MAXSPAN:
            v += 1
            for r in E:
                r["visit"] = v
            continue
        w = np.floor((np.array([r["t"] for r in E]) - E[0]["t"]) / WIN).astype(int)
        grp, cur, size = {}, 0, 0
        for i in sorted(set(w)):
            if size >= MIN_VISIT:
                cur += 1; size = 0
            grp[i] = cur; size += int((w == i).sum())
        if size < MIN_VISIT and cur > 0:
            for i in grp:
                if grp[i] == cur:
                    grp[i] = cur - 1
            cur -= 1
        for r, wi in zip(E, w):
            r["visit"] = v + 1 + grp[wi]
        v += cur + 1
    return rows


def header_lnlam(r, ra, dec):
    url = s3cut.S3 + r["access_url"].split("/ibe/data/spherex/")[-1]
    b0 = s3cut.rng(url, 0, 40319)
    h0, n0 = s3cut._hdr(b0)
    h1, _ = s3cut._hdr(b0, n0)
    if h1 is None:
        h1, _ = s3cut.head_at(url, n0)
    with s3cut.WCSLOCK:
        x, y = WCS(h1).all_world2pix([[ra, dec]], 0, quiet=True)[0]
    det = int(h1["DETECTOR"])
    X = (x + 1) - float(h1.get("CRPIX1A", 0.0)); Y = (y + 1) - float(h1.get("CRPIX2A", 0.0))
    xs, ys, lam = lvf_table(det)
    if not (1 <= X <= 2040 and 1 <= Y <= 2040):
        return det, np.nan
    i = int(np.clip(np.searchsorted(ys, Y) - 1, 0, len(ys) - 2)); j = int(np.clip(np.searchsorted(xs, X) - 1, 0, len(xs) - 2))
    ty = (Y - ys[i]) / (ys[i + 1] - ys[i]); tx = (X - xs[j]) / (xs[j + 1] - xs[j])
    val = ((1 - ty) * (1 - tx) * lam[i, j] + (1 - ty) * tx * lam[i, j + 1] + ty * (1 - tx) * lam[i + 1, j] + ty * tx * lam[i + 1, j + 1])
    return det, (float(np.log(val)) if val > 0 else np.nan)


def choose(rows):
    """Per detector: reference ln(lambda) minimising the worst visit's mismatch; PER_SLOT closest per visit."""
    keep, worst = [], {}
    vis = sorted({r["visit"] for r in rows})
    for d in range(1, 7):
        R = [r for r in rows if r["det"] == d and np.isfinite(r["lc"])]
        byv = {v: [r for r in R if r["visit"] == v] for v in vis}
        byv = {v: x for v, x in byv.items() if x}
        if len(byv) < 2:
            continue
        best = None
        for ref in sorted({r["lc"] for r in R}):
            w = max(min(abs(r["lc"] - ref) for r in x) for x in byv.values())
            if best is None or w < best[1]:
                best = (ref, w)
        worst[d] = round(best[1], 4)
        for v, x in byv.items():
            keep += sorted(x, key=lambda r: abs(r["lc"] - best[0]))[:PER_SLOT]
    return keep, worst


def one_cut(name, r, ra, dec):
    d = os.path.join(CACHE, name)
    fn = os.path.join(d, os.path.basename(r["access_url"]).replace(".fits", "_cut.fits"))
    bad = fn + ".bad"
    if os.path.exists(bad):
        return r, None, open(bad).read()
    if not os.path.exists(fn):
        try:
            s3cut.cutout(r["access_url"], ra, dec, SIZE, fn, ROWPOOL)
        except Exception as e:
            msg = f"failed {type(e).__name__}: {e}"
            if isinstance(e, (ValueError, FileNotFoundError)):
                open(bad, "w").write(msg)
            return r, None, msg
    try:
        with fits.open(fn) as h, s3cut.WCSLOCK:
            ny, nx = h["IMAGE"].data.shape
            x, y = WCS(h["IMAGE"].header).all_world2pix([[ra, dec]], 0, quiet=True)[0]
        if not (12 <= x <= nx - 13 and 12 <= y <= ny - 13):
            return r, None, "target outside cutout"
    except Exception as e:
        os.remove(fn)
        return r, None, f"unreadable {e}"
    return r, fn, "ok"


def field(F):
    name, ra, dec = F["name"], F["ra"], F["dec"]
    os.makedirs(os.path.join(CACHE, name), exist_ok=True)
    done = os.path.join(CACHE, name, "rows.json")
    if os.path.exists(done):
        return name, "cached"
    t0 = time.time()
    rows = []
    for coll in ("spherex_dr1", "spherex_qr3"):
        for r in sia(name, ra, dec, coll):
            r["t"] = float(r["t_min"]); r["coll"] = r["obs_collection"]; rows.append(r)
    seen, uniq = set(), []                       # the same exposure can appear in DR1 and QR3: keep the newer processing
    for r in sorted(rows, key=lambda r: r["coll"], reverse=True):
        k = "_".join(os.path.basename(r["access_url"]).split("_")[1:5])
        if k not in seen:
            seen.add(k); uniq.append(r)
    rows = visits(uniq)
    vis = {}
    for r in rows:
        vis.setdefault(r["visit"], []).append(r)
    big = sorted(v for v, x in vis.items() if len(x) >= MIN_VISIT)
    if len(big) > MAX_WINDOWS:                   # continuous coverage: windows spread over the whole time range
        big = [big[int(round(i))] for i in np.linspace(0, len(big) - 1, MAX_WINDOWS)]
    rows = [r for r in rows if r["visit"] in big]
    if len(big) < 2:
        json.dump(dict(target=name, ra=ra, dec=dec, size_deg=SIZE, rows=[], note=f"only {len(big)} usable visits"), open(done, "w"))
        return name, f"skipped: {len(big)} usable visits"
    # 24 / 16 tried 29 Nov: no faster (Wi-Fi ~14 Mbit/s + ~30k range reads per field), more failed cut-outs -> back to 8 / 6
    with ThreadPoolExecutor(int(os.environ.get("DL_HEAD_THREADS", 8))) as ex:
        futs = {ex.submit(header_lnlam, r, ra, dec): r for r in rows}
        for f in as_completed(futs):
            r = futs[f]
            try:
                r["det"], r["lc"] = f.result()
            except Exception:
                r["det"], r["lc"] = int(re.search(r"_\dD(\d)_", r["access_url"]).group(1)), np.nan
    keep, worst = choose(rows)
    got, fails = [], {}
    with ThreadPoolExecutor(int(os.environ.get("DL_CUT_THREADS", 6))) as ex:
        for f in as_completed([ex.submit(one_cut, name, r, ra, dec) for r in keep]):
            r, fn, st = f.result()
            if fn:
                got.append((r, fn))
            else:
                fails[r["access_url"]] = st
    out = [dict(file=fn, url=r["access_url"], obs_id=r["obs_id"], t_min=r["t"], band=r["energy_bandpassname"], em_min=float(r["em_min"]),
                em_max=float(r["em_max"]), coll=r["coll"], visit_dl=r["visit"], lc=r["lc"]) for r, fn in got]
    json.dump(dict(target=name, ra=ra, dec=dec, size_deg=SIZE, rows=out, n_new=len(out), kind=F["kind"], why=F["why"],
                   visits_used=big, n_sia=len(uniq), worst_dlnlam=worst, failed=len(fails)), open(done, "w"), indent=0)
    return name, (f"sia {len(uniq)} visits {len(big)} chose {len(keep)} ok {len(got)} fail {len(fails)} "
                  f"worst dlnlam {max(worst.values()) if worst else None} [{time.time() - t0:.0f}s]")


if __name__ == "__main__":
    os.makedirs(SIA, exist_ok=True); os.makedirs(CACHE, exist_ok=True)
    F = json.load(open(os.path.join(HERE, "fields21.json")))
    names = sys.argv[1:]
    for f in F:
        if names and f["name"] not in names:
            continue
        try:
            print(time.strftime("%H:%M:%S"), *field(f), flush=True)
        except Exception as e:
            print(time.strftime("%H:%M:%S"), f["name"], "FAILED", type(e).__name__, e, flush=True)
    print("DL21 DONE", flush=True)
