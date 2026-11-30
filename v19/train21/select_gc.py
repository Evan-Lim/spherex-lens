"""Add 10 globular clusters (GC_01..GC_10) to fields21.json -- the data gap found in cand21 (M22's core fooled the
held-out model).  From the Harris catalogue (VII/202, harris_gc.json via the CfA VizieR mirror):
  * the 3 brightest clusters with |b| < 10 deg (crowded, M22-like, near the bulge) and
  * the 7 brightest with |b| >= 10 deg,
  excluding M22 / M4 / M55 (already old patches), anything within 8 deg of the LMC or 4 deg of the SMC (same rule as
  select21: keeps the LMC location shortcut out), and anything within 0.3 deg of an existing patch or field.
Field centre = cluster centre (the core is the hard case).  usage: select_gc.py [--write]"""
import json, os, sys
import numpy as np
from astropy.coordinates import SkyCoord
import astropy.units as u

HERE = os.path.dirname(os.path.abspath(__file__))
LMC, SMC = SkyCoord(80.894, -69.756, unit="deg"), SkyCoord(13.187, -72.829, unit="deg")
OLD_GC = {"NGC 6656", "NGC 6121", "NGC 6809"}          # M22, M4, M55


def main():
    rows = json.load(open(os.path.join(HERE, "harris_gc.json")))
    F = json.load(open(os.path.join(HERE, "fields21.json")))
    F = [f for f in F if f["kind"] != "gc"]
    sys.path.insert(0, HERE)
    old = list(json.load(open(r"C:/Users/User/spherex-ml/v18/track4/sia/listing.json")).values())   # the 42 old patches
    taken = SkyCoord([f["ra"] for f in F] + [o["ra"] for o in old], [f["dec"] for f in F] + [o["dec"] for o in old], unit="deg")
    cand = []
    for r in rows:
        try:
            vt = float(r[6])
        except ValueError:
            continue
        c = SkyCoord(r[2], r[3], unit=(u.hourangle, u.deg))
        if r[0] in OLD_GC or c.separation(LMC).deg < 8 or c.separation(SMC).deg < 4 or c.separation(taken).deg.min() < 0.3:
            continue
        cand.append(dict(ngc=r[0], alias=r[1], c=c, vt=vt, b=float(r[5]), rc=r[8], rh=r[9]))
    low = sorted([x for x in cand if abs(x["b"]) < 10], key=lambda x: x["vt"])[:3]
    high = sorted([x for x in cand if abs(x["b"]) >= 10], key=lambda x: x["vt"])[:7]
    pick = sorted(low + high, key=lambda x: x["vt"])
    new = []
    for i, x in enumerate(pick, 1):
        ecl = x["c"].barycentrictrueecliptic
        new.append(dict(name=f"GC_{i:02d}", ra=round(float(x["c"].ra.deg), 6), dec=round(float(x["c"].dec.deg), 6), kind="gc",
                        why=f"globular cluster {x['ngc']}{' (' + x['alias'] + ')' if x['alias'] else ''} Vt={x['vt']:.2f} "
                            f"r_core={x['rc']}' r_half={x['rh']}' (Harris VII/202)",
                        beta=round(float(ecl.lat.deg), 1), gal_b=round(x["b"], 1)))
    for n in new:
        print(n["name"], f"{n['ra']:9.4f} {n['dec']:+8.4f}  b={n['gal_b']:+6.1f} beta={n['beta']:+6.1f}  {n['why']}")
    if "--write" in sys.argv:
        json.dump(F + new, open(os.path.join(HERE, "fields21.json"), "w"), indent=1)
        print("fields21.json now", len(F + new), "fields")


if __name__ == "__main__":
    main()
