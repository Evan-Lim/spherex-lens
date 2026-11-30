"""JPL sb_ident (two-pass, geocentric) with the exact request format of track3/sbq.py, so Track 3's cache
is reused; new answers are cached in track5/cache/sbident.  Thread-safe; at most MAXC concurrent requests."""
import json
import os
import threading
import time

import t5
import sbq                      # track3 helpers for formatting / parsing

MAXC = int(os.environ.get("JPL_CONC", "3"))
_sem = threading.Semaphore(MAXC)
_lock = threading.Lock()
_last = [0.0]


def params(ra, dec, mjd, hw_ra, hw_dec, vlim=21.5):
    return {"mpc-code": "500", "obs-time": sbq.obs_time(mjd), "fov-ra-center": sbq.ra_p(ra), "fov-dec-center": sbq.de_p(dec),
            "fov-ra-hwidth": f"{min(hw_ra, 9.99):.4f}", "fov-dec-hwidth": f"{hw_dec:.4f}", "two-pass": "true",
            "suppress-first-pass": "true", "mag-required": "true", "req-elem": "false", "vmag-lim": f"{vlim}"}


def cached(ra, dec, mjd, hw_ra, hw_dec, vlim=21.5):
    return t5.sb_cache_path(params(ra, dec, mjd, hw_ra, hw_dec, vlim))[1]


def query(ra, dec, mjd, hw_ra, hw_dec, vlim=21.5):
    p = params(ra, dec, mjd, hw_ra, hw_dec, vlim)
    cp, ok = t5.sb_cache_path(p)
    if ok:
        b = json.load(open(cp))
    else:
        os.makedirs(os.path.dirname(cp), exist_ok=True)
        with _sem:
            with _lock:
                wait = 1.0 - (time.time() - _last[0])
                if wait > 0:
                    time.sleep(wait)
                _last[0] = time.time()
            t0 = time.time()
            b = t5.get("https://ssd-api.jpl.nasa.gov/sb_ident.api", params=p, timeout=900, tries=6, backoff=20).json()
            t5.log("jpl.log", f"query {p['obs-time']} {p['fov-ra-center']} {p['fov-dec-center']} hw {p['fov-dec-hwidth']} "
                              f"{time.time() - t0:.0f}s n={len(b.get('data_second_pass') or [])}")
        if "signature" not in b:
            raise RuntimeError(str(b)[:300])
        t5.jdump(b, cp)
    return parse(b, mjd)


def parse(b, mjd=None):
    if mjd is None:
        import datetime as dt
        d = dt.datetime.strptime(b["summary"]["obs-time"].replace("_", " "), "%Y-%m-%d %H:%M:%S")
        mjd = (d - dt.datetime(1858, 11, 17)).total_seconds() / 86400
    f = b.get("fields_second") or b.get("fields_first") or []
    rows = []
    for r in b.get("data_second_pass") or b.get("data_first_pass") or []:
        d = dict(zip(f, r))
        try:
            rows.append({"designation": d["Object name"], "ra": sbq.parse_ra(d["Astrometric RA (hh:mm:ss)"]),
                         "dec": sbq.parse_dec(d["Astrometric Dec (dd mm'ss\")"]),
                         "v_mag": float(d["Visual magnitude (V)"]) if d.get("Visual magnitude (V)") not in (None, "") else None,
                         "ra_rate_arcsec_h": float(d.get('RA rate ("/h)') or "nan"),
                         "dec_rate_arcsec_h": float(d.get('Dec rate ("/h)') or "nan"), "mjd": float(mjd)})
        except Exception:
            continue
    return rows
