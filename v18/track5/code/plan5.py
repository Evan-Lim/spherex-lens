"""Plan the NEW frame pairs of astexam8.
 (1) sibling-detector pairs of Track 3's pairs (D1<->D4, D2<->D5, D3<->D6 see the same sky at the same moment, so the
     whole-frame JPL lists are shared) and Track 3 pairs that were planned but never got fields;
 (2) new-sky pairs: more ecliptic longitudes / times; each short-detector (D1-D3) plan also yields its long sibling.
Writes plan/framepairs5.json (only pairs that have no Track 3 fields) + plan/ast_<pid>.json.
"""
import glob
import json
import math
import os
import sys
from concurrent.futures import ThreadPoolExecutor

import t5
from t5 import np
import plan3                                   # pure helpers only (inside/epochs/tangent)
import sbq5
import sia5
from astropy.coordinates import SkyCoord, GeocentricTrueEcliptic
import astropy.units as u

PLAN = os.path.join(t5.HERE, "plan")
os.makedirs(PLAN, exist_ok=True)
SIB = {"D1": "D4", "D4": "D1", "D2": "D5", "D5": "D2", "D3": "D6", "D6": "D3"}
OLD = json.load(open(os.path.join(t5.T3, "plan", "framepairs.json")))
NEW_LAMS = [int(x) for x in os.environ.get("NEW_LAMS", "60,120,130,140,230,240,300,310,5,25,45,155,175,195,215,325,345").split(",")]
PER_LAM = int(os.environ.get("PER_LAM", "3"))
CLASH_R = float(os.environ.get("CLASH_R", "4.0"))
B_MAXSEP = float(os.environ.get("B_MAXSEP", "1.2"))
DETS = ["SPHEREx-" + d for d in os.environ.get("DETS", "D1,D2,D3").split(",")]


def ecl_point(lam):
    c = SkyCoord(lon=lam * u.deg, lat=0 * u.deg, frame=GeocentricTrueEcliptic(obstime="J2026")).icrs
    return float(c.ra.deg), float(c.dec.deg), float(c.galactic.b.deg)


def used_old():
    n = {}
    for f in glob.glob(os.path.join(t5.T3, "specs2", "*.json")):
        g = json.load(open(f))["group"]
        n[g] = n.get(g, 0) + 1
    return n


def find_row(rows, obs_id, band):
    for r in rows:
        if r["obs_id"] == obs_id and r["band"] == band:
            return r
    return None


def jpl_frame(r):
    hw = 2.05
    return sbq5.query(r["ra"], r["dec"], r["t"], hw / max(math.cos(math.radians(r["dec"])), 0.2), hw)


def main():
    used = used_old()
    fp = os.path.join(PLAN, "framepairs5.json")
    prev = json.load(open(fp)) if os.path.exists(fp) else []
    out = []
    ids = {p["id"] for p in OLD}
    # ---- (1) siblings / unused Track 3 pairs
    for p in OLD:
        lam = p["lam"]
        ra0, dec0, _ = ecl_point(lam)
        src_ast = os.path.join(t5.T3, "plan", f"ast_{p['id']}.json")
        if not os.path.exists(src_ast):
            continue
        cands = [p] if used.get(p["id"], 0) == 0 else []
        det = p["band"][-2:]
        rows = sia5.sia(ra0, dec0)
        a = find_row(rows, p["A"]["obs_id"], f"SPHEREx-{SIB[det]}"); b = find_row(rows, p["B"]["obs_id"], f"SPHEREx-{SIB[det]}")
        if a and b:
            q = {"id": f"S{p['id'].replace(det, SIB[det])}", "lam": lam, "band": a["band"], "A": a, "B": b,
                 "sep_deg": t5.sep(a["ra"], a["dec"], b["ra"], b["dec"]) / 3600, "sibling_of": p["id"]}
            # skip if an identical pair (same obs ids and band) is already in Track 3's plan
            if not any(o["band"] == q["band"] and o["A"]["obs_id"] == a["obs_id"] and o["B"]["obs_id"] == b["obs_id"] for o in OLD):
                cands.append(q)
        for q in cands:
            if any(o["band"] == q["band"] and o["A"]["obs_id"] == q["A"]["obs_id"] and o["B"]["obs_id"] == q["B"]["obs_id"] for o in out):
                continue
            dst = os.path.join(PLAN, f"ast_{q['id']}.json")
            if not os.path.exists(dst):
                t5.jdump(json.load(open(src_ast)), dst)
            q = dict(q, kind="sibling" if q is not p else "t3_unused", sky=p["id"])
            out.append(q)
    print(len(out), "sibling/unused pairs", flush=True)
    # ---- (2) new sky / new times
    used_t = [(p[s]["t"], p[s]["ra"], p[s]["dec"]) for p in OLD + prev for s in ("A", "B")]

    def clash(r):          # same moment AND overlapping sky (same asteroid snapshot); other sky at the same time is fine
        return any(abs(r["t"] - t) < 1.5 and t5.sep(r["ra"], r["dec"], ra_, de_) / 3600 < CLASH_R for t, ra_, de_ in used_t)
    have = {p["id"] for p in out}
    out += [p for p in prev if p["id"] not in have]
    plans = []
    for lam in NEW_LAMS:
        ra0, dec0, b = ecl_point(lam)
        if abs(b) < 15:
            print(f"lambda {lam}: |b|={abs(b):.0f} skipped"); continue
        try:
            rows = sia5.sia(round(ra0, 4), round(dec0, 4))
        except Exception as e:
            t5.log("plan.log", f"sia lambda {lam}: {e}"); continue
        eps = plan3.epochs(rows)
        if len(eps) < 2:
            continue
        order = sorted([r for r in rows if r["band"] in DETS],
                       key=lambda r: t5.sep(r["ra"], r["dec"], ra0, dec0))
        added, dets_used = 0, []
        for a in order:
            if added >= PER_LAM:
                break
            if clash(a) or dets_used.count(a["band"]) >= 1 + PER_LAM // 3:
                continue
            ea = [i for i, (lo, hi) in enumerate(eps) if lo <= a["t"] <= hi][0]
            Bs = [r for r in rows if r["band"] == a["band"] and not (eps[ea][0] <= r["t"] <= eps[ea][1])
                  and not clash(r)]
            if not Bs:
                continue
            bb = min(Bs, key=lambda r: t5.sep(r["ra"], r["dec"], a["ra"], a["dec"]))
            if t5.sep(bb["ra"], bb["dec"], a["ra"], a["dec"]) / 3600 > B_MAXSEP:
                continue
            sib_a = find_row(rows, a["obs_id"], "SPHEREx-" + SIB[a["band"][-2:]])
            sib_b = find_row(rows, bb["obs_id"], "SPHEREx-" + SIB[a["band"][-2:]])
            pid = f"N{lam:03d}_{a['band'][-2:]}_t{int(a['t'])}"
            plans.append((lam, pid, a, bb, sib_a, sib_b))
            used_t += [(a["t"], a["ra"], a["dec"]), (bb["t"], bb["ra"], bb["dec"])]; added += 1; dets_used.append(a["band"])
    print(len(plans), "new-sky plans", flush=True)
    if os.environ.get("DRY"):
        import collections
        print(collections.Counter(p[2]["band"] for p in plans), collections.Counter(p[0] for p in plans)); return

    def run(pl):
        lam, pid, a, bb, sa, sb = pl
        try:
            LA = jpl_frame(a); LB = jpl_frame(bb)
        except Exception as e:
            t5.log("plan.log", f"{pid}: sb_ident failed {e}"); return []
        t5.jdump({"A": LA, "B": LB}, os.path.join(PLAN, f"ast_{pid}.json"))
        res = [{"id": pid, "lam": lam, "band": a["band"], "A": a, "B": bb, "sep_deg": t5.sep(a["ra"], a["dec"], bb["ra"], bb["dec"]) / 3600,
                "kind": "new_sky", "sky": pid}]
        if sa and sb:
            sid = pid.replace(a["band"][-2:], sa["band"][-2:])
            t5.jdump({"A": LA, "B": LB}, os.path.join(PLAN, f"ast_{sid}.json"))
            res.append({"id": sid, "lam": lam, "band": sa["band"], "A": sa, "B": sb, "sep_deg": res[0]["sep_deg"], "kind": "new_sky_sibling", "sky": pid})
        t5.log("plan.log", f"{pid}: A {len(LA)} B {len(LB)} sep {res[0]['sep_deg']:.2f}")
        return res
    with ThreadPoolExecutor(max_workers=2) as ex:
        for res in ex.map(run, plans):
            out += res
            t5.jdump(out, os.path.join(PLAN, "framepairs5.json"))
    t5.jdump(out, os.path.join(PLAN, "framepairs5.json"))
    import collections
    print(len(out), "new frame pairs", collections.Counter(p["band"] for p in out), collections.Counter(p["kind"] for p in out))


if __name__ == "__main__":
    main()
