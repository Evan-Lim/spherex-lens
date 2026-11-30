"""
Plan astexam7: ecliptic points -> SPHEREx exposure lists (IRSA SIA2 point query) -> frame pairs
(same detector, two survey epochs) -> JPL sb_ident (two-pass) on each whole frame -> candidate fields.
Writes plan/framepairs.json and plan/candidates.json.
"""
import json
import math
import os
import sys

import t3common as T
from t3common import np
from astropy.coordinates import SkyCoord, GeocentricTrueEcliptic
import astropy.units as u
from astropy.io.votable import parse_single_table
from matplotlib.path import Path
import sbq

PLAN = os.path.join(T.HERE, "plan"); os.makedirs(PLAN, exist_ok=True)
LAMBDAS = [0, 20, 40, 150, 170, 190, 210, 330, 350]      # avoid the galactic-plane crossings (~90, ~270)
DET_ROT = [("D1", "D4"), ("D2", "D5"), ("D3", "D6")]


def sia(ra, dec):
    cp = os.path.join(T.CACHE, f"sia_{ra:.4f}_{dec:.4f}.xml")
    if not os.path.exists(cp):
        r = T.get("https://irsa.ipac.caltech.edu/SIA", params={
            "POS": f"CIRCLE {ra} {dec} 0.001", "COLLECTION": "spherex_dr1", "RESPONSEFORMAT": "VOTable"},
            timeout=180, tries=8, backoff=15)
        open(cp, "wb").write(r.content)
    t = parse_single_table(cp).to_table(use_names_over_ids=True)
    rows = []
    for r in t:
        if str(r["dataproduct_subtype"]) != "science":
            continue
        reg = [float(v) for v in str(r["s_region"]).split()[2:]]
        key = json.loads(str(r["cloud_access"]))["aws"]["key"]
        rows.append({"obs_id": str(r["obs_id"]), "band": str(r["energy_bandpassname"]), "t": float(r["t_min"] + r["t_max"]) / 2,
                     "ra": float(r["s_ra"]), "dec": float(r["s_dec"]), "poly": list(zip(reg[0::2], reg[1::2]))[:4],
                     "key": key, "url": str(r["access_url"])})
    return rows


def tangent(ra, dec, ra0, dec0):
    c = SkyCoord(ra * u.deg, dec * u.deg).transform_to(SkyCoord(ra0 * u.deg, dec0 * u.deg).skyoffset_frame())
    return np.c_[np.atleast_1d(c.lon.deg), np.atleast_1d(c.lat.deg)]


def inside(poly, ra, dec, ra0, dec0, margin_deg):
    P = tangent(np.array([p[0] for p in poly]), np.array([p[1] for p in poly]), ra0, dec0)
    cen = P.mean(0)
    shrink = []                                     # pull vertices toward the centre by margin
    for v in P:
        d = v - cen; n = np.hypot(*d)
        shrink.append(cen + d * max(n - margin_deg * 1.42, 0) / n)
    return Path(np.array(shrink)).contains_points(tangent(np.asarray(ra), np.asarray(dec), ra0, dec0))


def epochs(rows):
    ts = sorted({round(r["t"], 3) for r in rows}); groups, cur = [], []
    for t in ts:
        if cur and t - cur[-1] > 30:
            groups.append(cur); cur = []
        cur.append(t)
    groups.append(cur)
    return [(g[0] - 1e-3, g[-1] + 1e-3) for g in groups]


def main():
    pairs = []
    for k, lam in enumerate(LAMBDAS):
        c = SkyCoord(lon=lam * u.deg, lat=0 * u.deg, frame=GeocentricTrueEcliptic(obstime="J2026")).icrs
        rows = sia(float(c.ra.deg), float(c.dec.deg))
        eps = epochs(rows)
        T.log("plan.log", f"lambda {lam}: {len(rows)} rows, epochs {[(round(a), round(b)) for a, b in eps]}")
        if len(eps) < 2:
            continue
        for det in DET_ROT[k % 3]:
            band = f"SPHEREx-{det}"
            A = [r for r in rows if r["band"] == band and eps[0][0] <= r["t"] <= eps[0][1]]
            B = [r for r in rows if r["band"] == band and eps[1][0] <= r["t"] <= eps[1][1]]
            if not A or not B:
                continue
            a = min(A, key=lambda r: T.sep(r["ra"], r["dec"], float(c.ra.deg), float(c.dec.deg)))
            b = min(B, key=lambda r: T.sep(r["ra"], r["dec"], a["ra"], a["dec"]))
            pairs.append({"id": f"L{lam:03d}_{det}", "lam": lam, "band": band, "A": a, "B": b,
                          "sep_deg": T.sep(a["ra"], a["dec"], b["ra"], b["dec"]) / 3600})
    T.jdump(pairs, os.path.join(PLAN, "framepairs.json"))
    print(len(pairs), "frame pairs")
    cands = []
    for p in pairs:
        A, B = p["A"], p["B"]
        hw = 2.05
        cosd = max(math.cos(math.radians(A["dec"])), 0.2)
        try:
            ra_A = sbq.query(A["ra"], A["dec"], A["t"], hw / cosd, hw)
            cosb = max(math.cos(math.radians(B["dec"])), 0.2)
            ra_B = sbq.query(B["ra"], B["dec"], B["t"], hw / cosb, hw)
        except Exception as e:
            T.log("plan.log", f"{p['id']}: sb_ident failed {e}"); continue
        p["n_ast_A"], p["n_ast_B"] = len(ra_A), len(ra_B)
        if not ra_A:
            continue
        ras = np.array([q["ra"] for q in ra_A]); decs = np.array([q["dec"] for q in ra_A])
        inA = inside(A["poly"], ras, decs, A["ra"], A["dec"], 0.15)
        inB = inside(B["poly"], ras, decs, A["ra"], A["dec"], 0.15)
        for q, ok in zip(ra_A, inA & inB):
            if ok and q.get("v_mag") is not None and q["v_mag"] <= 20.5:
                cands.append(dict(q, pair=p["id"]))
        T.log("plan.log", f"{p['id']}: A {len(ra_A)} B {len(ra_B)} asteroids; in overlap V<=20.5: {sum(1 for c_ in cands if c_['pair'] == p['id'])}")
        T.jdump({"A": ra_A, "B": ra_B}, os.path.join(PLAN, f"ast_{p['id']}.json"))
    T.jdump(pairs, os.path.join(PLAN, "framepairs.json"))
    T.jdump(cands, os.path.join(PLAN, "candidates.json"))
    v = np.array([c_["v_mag"] for c_ in cands])
    print(len(cands), "candidates; V bins <17/17-19/19-20.5:", int((v < 17).sum()), int(((v >= 17) & (v < 19)).sum()), int((v >= 19).sum()))


if __name__ == "__main__":
    main()
