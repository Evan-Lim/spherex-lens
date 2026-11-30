"""L2: JPL sb_ident at the PARTNER exposure's epoch for every field spec (old Track 3 specs2 + new track5 specs).
Fields sharing a partner exposure (same obs_id and same sky: D1/D4, D2/D5, D3/D6 see the same sky) share one query
whose box covers all of them.  Output: cache/partner_ast/<field>.json = asteroids within 0.2 deg at the partner epoch.
    python partner_jpl.py "<spec glob>" ["<spec glob>" ...]
"""
import glob
import json
import math
import os
import sys
from concurrent.futures import ThreadPoolExecutor

import t5
import sbq5

OUT = os.path.join(t5.CACHE, "partner_ast")
os.makedirs(OUT, exist_ok=True)
SKY = {"D1": 1, "D4": 1, "D2": 2, "D5": 2, "D3": 3, "D6": 3}


def within(rows, ra, dec, rad):
    c = math.cos(math.radians(dec))
    return [r for r in rows if abs(r["dec"] - dec) < rad and
            math.hypot(((r["ra"] - ra + 180) % 360 - 180) * c, r["dec"] - dec) < rad]


def main(globs):
    specs = []
    for g in globs:
        specs += sorted(glob.glob(g))
    groups = {}
    for sp in specs:
        s = json.load(open(sp))
        P = [x for x in s["exposures"] if x.get("role") == "partner"][0]
        key = (P["obs_id"], SKY[s["band"][-2:]], round(P["mjd"], 5))
        groups.setdefault(key, []).append((s["name"], s["ra"], s["dec"], P["mjd"]))
    todo = [(k, v) for k, v in groups.items() if not all(os.path.exists(os.path.join(OUT, f"{n}.json")) for n, *_ in v)]
    print(f"{len(specs)} specs, {len(groups)} partner exposures, {len(todo)} to query", flush=True)

    def one(kv):
        key, flds = kv
        ras = [f[1] for f in flds]; decs = [f[2] for f in flds]
        ra0 = math.degrees(math.atan2(sum(math.sin(math.radians(r)) for r in ras), sum(math.cos(math.radians(r)) for r in ras))) % 360
        dec0 = sum(decs) / len(decs)
        hw_d = max(abs(d - dec0) for d in decs) + 0.25
        cosd = max(math.cos(math.radians(dec0)), 0.2)
        hw_r = max(abs(((r - ra0 + 180) % 360 - 180)) for r in ras) + 0.25 / cosd
        # round box so that re-runs with the same set hit the cache
        hw_d = math.ceil(hw_d * 20) / 20; hw_r = math.ceil(hw_r * 20) / 20
        try:
            rows = sbq5.query(ra0, dec0, flds[0][3], hw_r, hw_d)
        except Exception as e:
            t5.log("partner_jpl.log", f"{key}: FAILED {e}")
            return 0
        for name, ra, dec, mjd in flds:
            t5.jdump({"partner_obs": key[0], "mjd": mjd, "box": [ra0, dec0, hw_r, hw_d], "asteroids": within(rows, ra, dec, 0.2)},
                     os.path.join(OUT, f"{name}.json"))
        t5.log("partner_jpl.log", f"{key}: {len(flds)} fields, {len(rows)} asteroids in box")
        return len(flds)
    done = 0
    with ThreadPoolExecutor(max_workers=sbq5.MAXC) as ex:
        for k, n in enumerate(ex.map(one, todo)):
            done += n
            if k % 20 == 0:
                print(f"{k + 1}/{len(todo)} partner exposures, {done} fields", flush=True)
    print("done", done, flush=True)


if __name__ == "__main__":
    main(sys.argv[1:])
