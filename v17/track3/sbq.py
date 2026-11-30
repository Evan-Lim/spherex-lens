"""JPL sb_ident helpers (cached).  Positions geocentric, two-pass (numerically integrated)."""
import datetime as dt, json, os, hashlib, time
import t3common as T
_last = [0.0]
def obs_time(mjd):
    return (dt.datetime(1858, 11, 17) + dt.timedelta(days=float(mjd))).strftime("%Y-%m-%d_%H:%M:%S")
def ra_p(ra):
    h = (ra % 360) / 15; H = int(h); m = (h - H) * 60; M = int(m); s = (m - M) * 60
    return f"{H:02d}-{M:02d}-{s:05.2f}"
def de_p(de):
    sg = "M" if de < 0 else ""; a = abs(de); D = int(a); m = (a - D) * 60; M = int(m); s = (m - M) * 60
    return f"{sg}{D:02d}-{M:02d}-{s:04.1f}"
def parse_ra(t):
    h, m, s = [float(x) for x in t.replace(":", " ").split()]; return 15 * (h + m / 60 + s / 3600)
def parse_dec(t):
    t = t.replace("'", " ").replace('"', " ").strip(); sg = -1 if t.startswith("-") else 1
    d, m, s = [abs(float(x)) for x in t.lstrip("+-").split()]; return sg * (d + m / 60 + s / 3600)
def query(ra, dec, mjd, hw_ra, hw_dec, vlim=21.5):
    p = {"mpc-code": "500", "obs-time": obs_time(mjd), "fov-ra-center": ra_p(ra), "fov-dec-center": de_p(dec),
         "fov-ra-hwidth": f"{min(hw_ra, 9.99):.4f}", "fov-dec-hwidth": f"{hw_dec:.4f}", "two-pass": "true",
         "suppress-first-pass": "true", "mag-required": "true", "req-elem": "false", "vmag-lim": f"{vlim}"}
    key = hashlib.md5(json.dumps(p, sort_keys=True).encode()).hexdigest()
    cp = os.path.join(T.CACHE, "sbident", key + ".json"); os.makedirs(os.path.dirname(cp), exist_ok=True)
    if os.path.exists(cp):
        b = json.load(open(cp))
    else:
        wait = 2.0 - (time.time() - _last[0])
        if wait > 0: time.sleep(wait)
        b = T.get("https://ssd-api.jpl.nasa.gov/sb_ident.api", params=p, timeout=900, tries=6, backoff=20).json()
        _last[0] = time.time()
        if "signature" not in b: raise RuntimeError(str(b)[:300])
        T.jdump(b, cp)
    f = b.get("fields_second") or b.get("fields_first") or []
    rows = []
    for r in b.get("data_second_pass") or b.get("data_first_pass") or []:
        d = dict(zip(f, r))
        try:
            rows.append({"designation": d["Object name"], "ra": parse_ra(d["Astrometric RA (hh:mm:ss)"]),
                         "dec": parse_dec(d["Astrometric Dec (dd mm'ss\")"]),
                         "v_mag": float(d["Visual magnitude (V)"]) if d.get("Visual magnitude (V)") not in (None, "") else None,
                         "ra_rate_arcsec_h": float(d.get('RA rate ("/h)') or "nan"), "dec_rate_arcsec_h": float(d.get('Dec rate ("/h)') or "nan"),
                         "mjd": float(mjd)})
        except Exception:
            continue
    return rows
