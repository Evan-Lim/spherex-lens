"""Count SPHEREx exposures + visits (20-day gaps) at test points around the north ecliptic pole (point SIA query)."""
import os as _os, sys as _sys; _sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))  # run from experiments/: modules and data live in train21/
import sys, os, json, numpy as np, requests, xml.etree.ElementTree as ET
from astropy.coordinates import SkyCoord, GeocentricTrueEcliptic
import astropy.units as u
NS = "{http://www.ivoa.net/xml/VOTable/v1.3}"
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "sia")
def q(ra, dec, coll):
    r = requests.get("https://irsa.ipac.caltech.edu/SIA", params={"POS": f"CIRCLE {ra} {dec} 0.001", "COLLECTION": coll}, timeout=(15, 200))
    r.raise_for_status(); root = ET.fromstring(r.content)
    f = [x.get("name") for x in root.iter(NS + "FIELD")]
    return [dict(zip(f, [(td.text or "").strip() for td in tr.findall(NS + "TD")])) for tr in root.iter(NS + "TR")], r.content
def visits(t):
    t = sorted(t); v = []
    for x in t:
        if not v or x - v[-1][-1] > 20: v.append([x])
        else: v[-1].append(x)
    return v
for name, lam, beta in [(a.split(",")[0], float(a.split(",")[1]), float(a.split(",")[2])) for a in sys.argv[1:]]:
    c = SkyCoord(lon=lam * u.deg, lat=beta * u.deg, frame=GeocentricTrueEcliptic()).icrs
    n = 0; t = []
    for coll in ("spherex_dr1", "spherex_qr3"):
        rows, raw = q(c.ra.deg, c.dec.deg, coll)
        open(os.path.join(OUT, f"{name}_{coll}.xml"), "wb").write(raw)
        rows = [r for r in rows if r.get("dataproduct_type") == "image" and r.get("access_url", "").endswith(".fits")]
        n += len(rows); t += [float(r["t_min"]) for r in rows]
    v = visits(t)
    span = (max(t) - min(t)) if t else 0
    print(f"{name:10s} beta={beta:5.1f} ra={c.ra.deg:8.3f} dec={c.dec.deg:7.3f} gal_b={c.galactic.b.deg:5.1f} exposures={n:5d} visits={len(v)} span={span:.0f}d sizes={'/'.join(str(len(x)) for x in v)[:60]}", flush=True)
