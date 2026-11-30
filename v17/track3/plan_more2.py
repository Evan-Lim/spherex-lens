"""Extra frame pairs at other times (different asteroid snapshots) for the same ecliptic points."""
import json, math, os, sys
import t3common as T
from t3common import np
from astropy.coordinates import SkyCoord, GeocentricTrueEcliptic
import astropy.units as u
import plan3, sbq
PER_LAMBDA = int(os.environ.get("PER_LAMBDA", "2"))
LAMS = [int(x) for x in os.environ.get("LAMS", "10,30,50,160,180,200,220,320,340").split(",")]
DETS = ["D1", "D2", "D3", "D4", "D5", "D6"]
pairs = json.load(open(os.path.join(plan3.PLAN, "framepairs.json")))
for k, lam in enumerate(LAMS):
    c = SkyCoord(lon=lam * u.deg, lat=0 * u.deg, frame=GeocentricTrueEcliptic(obstime="J2026")).icrs
    rows = plan3.sia(float(c.ra.deg), float(c.dec.deg)); eps = plan3.epochs(rows)
    used_t = [p["A"]["t"] for p in pairs if p["lam"] == lam] + [p["B"]["t"] for p in pairs if p["lam"] == lam]
    added = 0
    # candidate A frames from any epoch, any detector; B from a different epoch, same detector
    order = sorted([r for r in rows if r["band"] in ("SPHEREx-D1", "SPHEREx-D2", "SPHEREx-D3")], key=lambda r: T.sep(r["ra"], r["dec"], float(c.ra.deg), float(c.dec.deg)))
    for a in order:
        if added >= PER_LAMBDA:
            break
        if any(abs(a["t"] - t) < 1.5 for t in used_t):
            continue
        ea = [i for i, (lo, hi) in enumerate(eps) if lo <= a["t"] <= hi][0]
        Bs = [r for r in rows if r["band"] == a["band"] and not (eps[ea][0] <= r["t"] <= eps[ea][1])
              and all(abs(r["t"] - t) >= 1.5 for t in used_t)]
        if not Bs:
            continue
        b = min(Bs, key=lambda r: T.sep(r["ra"], r["dec"], a["ra"], a["dec"]))
        if T.sep(r["ra"] if False else b["ra"], b["dec"], a["ra"], a["dec"]) / 3600 > 1.2:
            continue
        pid = f"L{lam:03d}_{a['band'][-2:]}_t{int(a['t'])}"
        p = {"id": pid, "lam": lam, "band": a["band"], "A": a, "B": b, "sep_deg": T.sep(a["ra"], a["dec"], b["ra"], b["dec"]) / 3600}
        hw = 2.05
        try:
            LA = sbq.query(a["ra"], a["dec"], a["t"], hw / max(math.cos(math.radians(a["dec"])), 0.2), hw)
            LB = sbq.query(b["ra"], b["dec"], b["t"], hw / max(math.cos(math.radians(b["dec"])), 0.2), hw)
        except Exception as e:
            T.log("plan.log", f"{pid}: sb_ident failed {e}"); continue
        T.jdump({"A": LA, "B": LB}, os.path.join(plan3.PLAN, f"ast_{pid}.json"))
        pairs.append(p); used_t += [a["t"], b["t"]]; added += 1
        T.jdump(pairs, os.path.join(plan3.PLAN, "framepairs.json"))
        T.log("plan.log", f"{pid}: A {len(LA)} B {len(LB)} (extra pair, sep {p['sep_deg']:.2f} deg)")
print("pairs now", len(pairs))
