"""L2 (cheaper): JPL sb_ident at the PARTNER exposure epoch for every field, with partner exposures clustered in time
(<= 16 h span, query at the middle) and sky (<= 3 deg); every object is moved linearly (JPL rates) from the query time
to each field's exact partner mid-time.  Validated on exact queries: linear motion error p50 0.0" / p99 0.1" for
|dt| < 6 h and p50 2.0" / p99 2.8" for 6-24 h, far inside the 12.3" match radius.  Objects moving faster than
~65"/h can leave the query box margin (0.15 deg) and are missed.
Output cache/partner_ast/<field>.json (same format as partner_jpl.py; existing exact results are kept).
    python partner_jpl2.py "<spec glob>" [...]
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
SPAN_D = 16 / 24
SKY_R = 3.0
MARGIN = 0.15


def move(q, dt_h):
    rr = q.get("ra_rate_arcsec_h"); dr = q.get("dec_rate_arcsec_h")
    rr = 0.0 if rr is None or rr != rr else rr; dr = 0.0 if dr is None or dr != dr else dr
    c = max(math.cos(math.radians(q["dec"])), 1e-3)
    return dict(q, ra=(q["ra"] + rr * dt_h / 3600 / c) % 360, dec=q["dec"] + dr * dt_h / 3600, moved_h=dt_h)


def within(rows, ra, dec, rad):
    c = math.cos(math.radians(dec))
    return [r for r in rows if abs(r["dec"] - dec) < rad and
            math.hypot(((r["ra"] - ra + 180) % 360 - 180) * c, r["dec"] - dec) < rad]


def cache_index():
    import glob as _g
    import sbq
    out = []
    for base in (os.path.join(t5.T3, "cache", "sbident"), os.path.join(t5.CACHE, "sbident")):
        for p in _g.glob(os.path.join(base, "*.json")):
            try:
                sm = json.load(open(p))["summary"]
                t = sm["obs-time"].replace("_", " ")
                import datetime as dt
                d = dt.datetime.strptime(t, "%Y-%m-%d %H:%M:%S")
                mjd = (d - dt.datetime(1858, 11, 17)).total_seconds() / 86400
                ra = sbq.parse_ra(sm["fov-ra-center"].replace("-", " ")) if False else _ra(sm["fov-ra-center"])
                out.append((mjd, ra, _dec(sm["fov-dec-center"]), float(sm["fov-ra-hwidth"]), float(sm["fov-dec-hwidth"]), p))
            except Exception:
                continue
    return out


def _ra(s):
    h, m, x = [float(v) for v in s.split("-")]
    return 15 * (h + m / 60 + x / 3600)


def _dec(s):
    sg = -1 if s.startswith("M") else 1
    d, m, x = [float(v) for v in s.lstrip("M").split("-")]
    return sg * (d + m / 60 + x / 3600)


def main(globs):
    pts = []
    for g in globs:
        for sp in sorted(glob.glob(g)):
            s = json.load(open(sp))
            if os.path.exists(os.path.join(OUT, f"{s['name']}.json")):
                continue
            P = [x for x in s["exposures"] if x.get("role") == "partner"][0]
            pts.append((P["mjd"], s["ra"], s["dec"], s["name"], P["obs_id"]))
    pts.sort()
    # 0) reuse any cached sb_ident answer (Track 3 / Track 5) within 8 h whose box covers the field (+ motion margin)
    idx = cache_index()
    rest = []
    reused = 0
    for p in pts:
        hit = None
        for (tq, ra0, dec0, hwr, hwd, path) in idx:
            dt_h = (p[0] - tq) * 24
            if abs(dt_h) > 8:
                continue
            m = 0.2 + abs(dt_h) * 65 / 3600
            if abs(p[2] - dec0) <= hwd - m and abs((p[1] - ra0 + 180) % 360 - 180) <= hwr - m / max(math.cos(math.radians(p[2])), 0.2):
                hit = (tq, path, dt_h); break
        if hit is None:
            rest.append(p); continue
        rows = sbq5.parse(json.load(open(hit[1])))
        near = [move(q, hit[2]) for q in within(rows, p[1], p[2], 0.2 + abs(hit[2]) * 100 / 3600)]
        t5.jdump({"partner_obs": p[4], "mjd": p[0], "query_mjd": hit[0], "dt_h": hit[2], "method": "cached_linear",
                  "asteroids": within(near, p[1], p[2], 0.2)}, os.path.join(OUT, f"{p[3]}.json"))
        reused += 1
    print(f"{reused} fields answered from cached queries", flush=True)
    pts = rest
    cl = []
    for p in pts:
        for c in cl:
            if p[0] - c["t0"] <= SPAN_D and t5.sep(p[1], p[2], c["ra"], c["dec"]) / 3600 <= SKY_R:
                c["m"].append(p); break
        else:
            cl.append(dict(t0=p[0], ra=p[1], dec=p[2], m=[p]))
    print(f"{len(pts)} fields to check, {len(cl)} JPL queries", flush=True)

    def one(c):
        m = c["m"]
        ts = [p[0] for p in m]
        tq = round((min(ts) + max(ts)) / 2, 4)
        ras = [p[1] for p in m]; decs = [p[2] for p in m]
        ra0 = math.degrees(math.atan2(sum(math.sin(math.radians(r)) for r in ras), sum(math.cos(math.radians(r)) for r in ras))) % 360
        dec0 = sum(decs) / len(decs)
        cosd = max(math.cos(math.radians(dec0)), 0.2)
        hw_d = math.ceil((max(abs(d - dec0) for d in decs) + 0.2 + MARGIN) * 20) / 20
        hw_r = math.ceil((max(abs((r - ra0 + 180) % 360 - 180) for r in ras) + (0.2 + MARGIN) / cosd) * 20) / 20
        try:
            rows = sbq5.query(ra0, dec0, tq, hw_r, hw_d)
        except Exception as e:
            t5.log("partner_jpl.log", f"cluster t={tq} n={len(m)}: FAILED {e}")
            return 0
        for (t, ra, dec, name, obs) in m:
            dt_h = (t - tq) * 24
            near = [move(q, dt_h) for q in within(rows, ra, dec, 0.2 + abs(dt_h) * 100 / 3600)]
            t5.jdump({"partner_obs": obs, "mjd": t, "query_mjd": tq, "dt_h": dt_h, "box": [ra0, dec0, hw_r, hw_d],
                      "method": "cluster_linear", "asteroids": within(near, ra, dec, 0.2)},
                     os.path.join(OUT, f"{name}.json"))
        t5.log("partner_jpl.log", f"cluster t={tq} n={len(m)} hw={hw_r:.2f}x{hw_d:.2f}: {len(rows)} asteroids")
        return len(m)
    done = 0
    with ThreadPoolExecutor(max_workers=sbq5.MAXC) as ex:
        for k, n in enumerate(ex.map(one, cl)):
            done += n
            if k % 10 == 0:
                print(f"{k + 1}/{len(cl)} queries, {done} fields", flush=True)
    print("done", done, flush=True)


if __name__ == "__main__":
    main(sys.argv[1:])
