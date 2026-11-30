"""S3 (audit22): choose ~600 more SPHEREx fields for v19 -- the 10x data round.

Goal: many real changing stars per cut-out OUTSIDE the LMC/SMC, spread over the sky (no region dominates, P24), of several
kinds, plus steady stars of every colour that share the cut-outs (P21/P22).

  lpv2  0.14 deg cells holding the most Gaia DR3 long-period variables (I/358/vlpv, G amplitude >= 0.2 mag)
  rrl   cells with the most Gaia DR3 RR Lyrae (I/358/vrrlyr)                                   -- blue, short-period
  yso2  cells with the most Gaia DR3 classifier YSOs (I/358/vclassre Class=YSO)                -- young, irregular
  gc2   the next brightest Harris globular clusters (VII/202; harris_gc.json), centre on the core  -- crowded (P26)
  rand  uniform random sky                                                                     -- steady stars, all colours
Caps: at most ZONE_CAP fields of one kind per 15x15 deg zone; excluded within 8 deg of the LMC, 4 deg of the SMC, 0.3 deg
of any existing / chosen field.  Catalogues are fetched all-sky in 2-deg Dec strips from the CfA VizieR mirror into
selcache/ (resumable).

A LOCKED TEST SET (S6, P29): 20% of the new fields of each kind, chosen at random now (seed 22), go to test22.json.
They are never used for training or tuning; the v19 gates are judged on them.
usage: select22.py [--write]"""
import json, os, sys, time
import numpy as np, requests
from astropy.coordinates import SkyCoord, GeocentricTrueEcliptic
import astropy.units as u

HERE = os.path.dirname(os.path.abspath(__file__))
VIZ = "https://vizier.cfa.harvard.edu/viz-bin/asu-tsv"
SEL = os.path.join(HERE, "selcache"); os.makedirs(SEL, exist_ok=True)
CELL, ZONE = 0.14, 15.0
TARGET = {"lpv2": 430, "rrl": 45, "yso2": 50, "gc2": 35, "rand": 40}
MIN_N = {"lpv2": 2, "rrl": 3, "yso2": 4}
ZONE_CAP = {"lpv2": 4, "rrl": 2, "yso2": 3}
LMC, SMC = (80.894, -69.756), (13.187, -72.829)
RNG = np.random.default_rng(22)
CATS = {"lpv2": ("I/358/vlpv", {"Amp": ">=0.2"}), "rrl": ("I/358/vrrlyr", {}), "yso2": ("I/358/vclassre", {"Class": "YSO"})}


def strip(kind, d0):
    fn = os.path.join(SEL, f"{kind}_{d0:+04d}.npy")
    if os.path.exists(fn):
        return np.load(fn)
    src, extra = CATS[kind]
    for k in range(6):
        try:
            t = requests.get(VIZ, params={"-source": src, "-out.max": "9999999", "-out": "RA_ICRS,DE_ICRS",
                                          "DE_ICRS": f"{d0}..{d0 + 2}", **extra}, timeout=600).text
            if "RA_ICRS" not in t:
                raise RuntimeError(t[:200])
            lines = [l for l in t.splitlines() if l and not l.startswith("#")][3:]
            a = np.array([[float(x) for x in l.split("\t")[:2]] for l in lines if l.strip()], float).reshape(-1, 2)
            np.save(fn, a)
            return a
        except Exception as e:
            print("retry", kind, d0, type(e).__name__, str(e)[:80], flush=True); time.sleep(10 * (k + 1))
    raise RuntimeError(f"{kind} strip {d0} failed")


def catalogue(kind):
    return np.vstack([strip(kind, d0) for d0 in range(-90, 90, 2)])


def sep_deg(ra, dec, ra2, dec2):
    r1, d1, r2, d2 = map(np.radians, (ra, dec, ra2, dec2))
    return np.degrees(np.arccos(np.clip(np.sin(d1) * np.sin(d2) + np.cos(d1) * np.cos(d2) * np.cos(r1 - r2), -1, 1)))


class Taken:
    def __init__(self, pts):
        self.ra = list(p[0] for p in pts); self.dec = list(p[1] for p in pts)

    def ok(self, ra, dec):
        if sep_deg(ra, dec, *LMC) < 8 or sep_deg(ra, dec, *SMC) < 4:
            return False
        return not self.ra or sep_deg(ra, dec, np.array(self.ra), np.array(self.dec)).min() >= 0.3

    def add(self, ra, dec):
        self.ra.append(ra); self.dec.append(dec)


def cells(a):
    """{cell: (n, mean ra, mean dec)} on a 0.14 deg grid (ra scaled by cos dec of the cell row)."""
    iy = np.floor(a[:, 1] / CELL).astype(int)
    c = np.cos(np.radians((iy + 0.5) * CELL))
    ix = np.floor(a[:, 0] * c / CELL).astype(int)
    key = iy.astype(np.int64) * 100000 + ix
    order = np.argsort(key); key, a = key[order], a[order]
    uk, start, cnt = np.unique(key, return_index=True, return_counts=True)
    out = []
    for k, s, n in zip(uk, start, cnt):
        if n >= 2:
            seg = a[s:s + n]
            ra = float(np.degrees(np.arctan2(np.sin(np.radians(seg[:, 0])).mean(), np.cos(np.radians(seg[:, 0])).mean())) % 360)
            out.append((int(n), ra, float(seg[:, 1].mean())))
    return sorted(out, key=lambda x: -x[0])


def zone(ra, dec):
    iy = int(np.floor((dec + 90) / ZONE)); c = max(np.cos(np.radians(dec)), 0.05)
    return iy, int(np.floor(ra * c / ZONE))


def gal_b(ra, dec):
    return float(SkyCoord(ra * u.deg, dec * u.deg).galactic.b.deg)


def beta(ra, dec):
    return float(SkyCoord(ra * u.deg, dec * u.deg).transform_to(GeocentricTrueEcliptic()).lat.deg)


def main():
    F = json.load(open(os.path.join(HERE, "fields21.json")))
    F = [f for f in F if f["kind"] not in set(TARGET) | {"lpv1"}]       # re-runnable
    old = list(json.load(open(r"C:/Users/User/spherex-ml/v18/track4/sia/listing.json")).values())
    T = Taken([(f["ra"], f["dec"]) for f in F] + [(o["ra"], o["dec"]) for o in old])
    new = []
    prefix = {"lpv2": "L2", "lpv1": "L1", "rrl": "RR", "yso2": "Y2", "gc2": "G2", "rand": "RN"}

    def add(kind, ra, dec, why):
        T.add(ra, dec)
        n = sum(x["kind"] == kind for x in new) + 1
        new.append(dict(name=f"{prefix[kind]}_{n:03d}", ra=round(ra, 6), dec=round(dec, 6), kind=kind, why=why,
                        beta=round(beta(ra, dec), 1), gal_b=round(gal_b(ra, dec), 1)))

    for kind in ("rrl", "yso2", "lpv2"):                              # rarer kinds first so they get their cells
        a = catalogue(kind)
        cs = cells(a)
        print(kind, "catalogue rows", len(a), "cells >=2:", len(cs), flush=True)
        per_zone = {}
        got = 0
        for n, ra, dec in cs:
            if got >= TARGET[kind] or n < MIN_N[kind]:
                break
            z = zone(ra, dec)
            if per_zone.get(z, 0) >= ZONE_CAP[kind] or not T.ok(ra, dec):
                continue
            per_zone[z] = per_zone.get(z, 0) + 1; got += 1
            add(kind, ra, dec, f"{n} Gaia DR3 {kind[:3].upper()} in a {CELL} deg cell")
        print(kind, "chosen", got, flush=True)
        if kind == "lpv2" and got < TARGET["lpv2"]:
            # not enough rich cells (they sit in the Milky Way plane): single LPVs AWAY from the plane (|b| > 10),
            # random order, at most 3 per zone -- balances the sky so "in the plane" can't become the new LMC shortcut
            need = TARGET["lpv2"] - got
            TARGET["lpv1"] = need
            b = SkyCoord(a[:, 0] * u.deg, a[:, 1] * u.deg).galactic.b.deg
            idx = np.where(np.abs(b) > 10)[0]; RNG.shuffle(idx)
            per1, got1 = {}, 0
            for i in idx:
                if got1 >= need:
                    break
                ra, dec = float(a[i, 0]), float(a[i, 1])
                z = zone(ra, dec)
                if per1.get(z, 0) >= 3 or not T.ok(ra, dec):
                    continue
                per1[z] = per1.get(z, 0) + 1; got1 += 1
                add("lpv1", ra, dec, "single Gaia DR3 LPV (G amplitude >= 0.2) away from the Milky Way plane")
            print("lpv1 chosen", got1, flush=True)
    # globular clusters: next brightest after GC_01..10
    H = json.load(open(os.path.join(HERE, "harris_gc.json")))
    OLD_GC = {"NGC 6656", "NGC 6121", "NGC 6809"} | {f["why"].split("globular cluster ")[1].split(" (")[0].split(" Vt")[0]
                                                        for f in F if f["kind"] == "gc"}
    rows = []
    for r in H:
        try:
            vt = float(r[6]); c = SkyCoord(r[2], r[3], unit=(u.hourangle, u.deg))
        except ValueError:
            continue
        rows.append((vt, r, c))
    got = 0
    for vt, r, c in sorted(rows, key=lambda x: x[0]):
        if got >= TARGET["gc2"]:
            break
        if r[0] in OLD_GC or not T.ok(c.ra.deg, c.dec.deg):
            continue
        got += 1
        add("gc2", float(c.ra.deg), float(c.dec.deg), f"globular cluster {r[0]}{' (' + r[1] + ')' if r[1] else ''} Vt={vt:.2f} (Harris VII/202)")
    print("gc2 chosen", got, flush=True)
    got = 0
    while got < TARGET["rand"]:
        ra = RNG.uniform(0, 360); dec = float(np.degrees(np.arcsin(RNG.uniform(-1, 1))))
        if T.ok(ra, dec):
            got += 1; add("rand", ra, dec, "uniform random sky (steady stars, all colours)")
    # locked test set: 20% of each kind
    test = []
    for kind in TARGET:
        names = [x["name"] for x in new if x["kind"] == kind]
        RNG.shuffle(names)
        test += sorted(names[:int(round(0.2 * len(names)))])
    import collections
    print("new fields", len(new), dict(collections.Counter(x["kind"] for x in new)), "locked test", len(test))
    print("|b|<10:", sum(abs(x["gal_b"]) < 10 for x in new), " |beta|>50:", sum(abs(x["beta"]) > 50 for x in new))
    if "--write" in sys.argv:
        json.dump(F + new, open(os.path.join(HERE, "fields21.json"), "w"), indent=1)
        json.dump(dict(test=sorted(test), note="locked test fields (select22.py, seed 22): never train or tune on these"),
                  open(os.path.join(HERE, "test22.json"), "w"), indent=1)
        print("fields21.json now", len(F + new), "fields; test22.json", len(test))


if __name__ == "__main__":
    main()
