"""
Which answer-key variable stars really changed between the two SPHEREx visits (audit P8)?

    ATLAS_API_TOKEN=... python scripts/answer_key_changes.py [--cache data_cache]
                        [--lc-dir eval/atlas_lc] [--out eval/answer_key_changes.json]

For every VSX variable in each field's answer key (the field's deep visit pair), ask the ATLAS
forced-photometry server for the light curve from 15 days before the first visit to 15 days
after the second, then label the star:

  changed  |dm| >= 0.10 mag at >= 3 sigma in at least one band (c 420-650 nm, o 560-820 nm),
           no band contradicting the sign
  steady   every usable band |dm| < 0.05 and 3 sigma < 0.10, >= 3 points per window
  unknown  otherwise (no data near a visit, saturated in ATLAS near m 11, no reference flux)

ATLAS measures on difference images: uJy is the flux relative to its reference template, so
dF = median(uJy near visit B) - median(uJy near visit A) is the real change; the star's normal
flux comes from the nearest Gaia star (G for c, RP for o), else VSX max.  Optical change is a
proxy for the infrared change SPHEREx sees (long-period variables vary less in the infrared).
Light curves are cached in --lc-dir, so a re-run only fetches what is missing.
"""
import argparse
import json
import math
import os
import re
import sys
import time

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from spherexlens.eval import answer_key, harness  # noqa: E402

BASE = "https://fallingstar-data.com/forcedphot"
WIN, SAT, PAD = 5.0, 11.0, 15.0


def key_stars(cache):
    out = []
    for t in harness.list_fields(cache):
        f = harness.load_field(cache, t)
        pr = harness.deep_pair(f)
        if not pr:
            continue
        ma, mb = f["epoch_mjd"].get(pr[0]), f["epoch_mjd"].get(pr[1])
        if not (ma and mb):
            continue
        for k in answer_key.build_answer_key(f["catalogs"], ma, mb, f["wcs"], f["npix"], changes={}):
            if k["class"] == "vsx_variable":
                out.append({"field": t, "name": k["name"], "ra": k["ra"], "dec": k["dec"], "mag": k["mag"],
                            "mjd_a": ma, "mjd_b": mb, "catalogs": f["catalogs"]})
    return out


def _session(token):
    import requests
    s = requests.Session()
    s.headers.update({"Authorization": f"Token {token}", "Accept": "application/json"})
    return s


def _call(s, method, url, **kw):
    import requests
    for _ in range(20):
        try:
            r = s.request(method, url, timeout=60, **kw)
        except requests.RequestException:
            time.sleep(30)
            continue
        if r.status_code == 429:
            m = re.search(r"(\d+) second", r.text)
            time.sleep(int(m.group(1)) + 2 if m else 30)
            continue
        if r.status_code >= 500:
            time.sleep(30)
            continue
        return r
    raise RuntimeError(f"{method} {url} kept failing")


def fetch(stars, lc_dir, token, max_active=4):
    """Download missing light curves to lc_dir/<field>__<name>.txt."""
    os.makedirs(lc_dir, exist_ok=True)
    path = lambda s: os.path.join(lc_dir, re.sub(r"[^A-Za-z0-9_.+-]", "_", f"{s['field']}__{s['name']}") + ".txt")
    todo = [s for s in stars if not os.path.exists(path(s))]
    if not todo:
        return path
    sess = _session(token)
    active = {}
    while todo or active:
        while todo and len(active) < max_active:
            s = todo.pop(0)
            r = _call(sess, "POST", f"{BASE}/queue/", data={"ra": s["ra"], "dec": s["dec"], "mjd_min": s["mjd_a"] - PAD,
                                                            "mjd_max": s["mjd_b"] + PAD, "send_email": False})
            if r.status_code == 201:
                active[r.json()["url"]] = s
            else:
                todo.append(s)
                time.sleep(60)
        time.sleep(15)
        for url, s in list(active.items()):
            r = _call(sess, "GET", url)
            if r.status_code != 200 or not r.json().get("finishtimestamp"):
                continue
            j = r.json()
            text = _call(sess, "GET", j["result_url"]).text if j.get("result_url") else f"# no result: {j.get('error_msg')}"
            with open(path(s), "w") as f:
                f.write(text)
            _call(sess, "DELETE", url)
            del active[url]
            print(f"  {s['field']} {s['name']}", flush=True)
    return path


def ref_mag(star, band):
    g = (star.get("catalogs") or {}).get("gaia") or []
    if g:
        ra = np.array([x["ra"] for x in g])
        de = np.array([x["dec"] for x in g])
        sep = np.hypot((ra - star["ra"]) * math.cos(math.radians(star["dec"])), de - star["dec"]) * 3600
        k = int(np.argmin(sep))
        if sep[k] < 3.0:
            m = g[k].get("rpmag" if band == "o" else "gmag") or g[k].get("gmag")
            if m is not None:
                return float(m)
    return float(star["mag"]) if star.get("mag") is not None else None


def label(star, text):
    """(label, reason, {band: details}) from one ATLAS forced-photometry text."""
    rows = [l.split() for l in text.splitlines() if l.strip() and not l.startswith("#")]
    if not rows:
        return "unknown", "no ATLAS data", {}
    mjd = np.array([float(r[0]) for r in rows]); f = np.array([float(r[3]) for r in rows])
    df = np.array([float(r[4]) for r in rows]); flt = np.array([r[5] for r in rows])
    err = np.array([int(r[6]) for r in rows])
    ok = (err == 0) & (df > 0) & np.isfinite(f)
    bands, verdicts = {}, []
    for b in ("c", "o"):
        A = ok & (flt == b) & (np.abs(mjd - star["mjd_a"]) <= WIN)
        B = ok & (flt == b) & (np.abs(mjd - star["mjd_b"]) <= WIN)
        if A.sum() < 3 or B.sum() < 3:
            continue
        m0 = ref_mag(star, b)
        if m0 is None:
            bands[b] = {"note": "no reference brightness"}
            continue
        if m0 < SAT:
            bands[b] = {"note": f"saturated in ATLAS (m {m0:.1f})"}
            continue
        F0 = 10 ** (-0.4 * (m0 - 23.9))
        fa, fb = np.median(f[A]), np.median(f[B])
        ea = max(1.2533 * np.std(f[A]) / math.sqrt(A.sum()), np.median(df[A]) / math.sqrt(A.sum()))
        eb = max(1.2533 * np.std(f[B]) / math.sqrt(B.sum()), np.median(df[B]) / math.sqrt(B.sum()))
        if F0 + fa <= 0 or F0 + fb <= 0:
            bands[b] = {"note": "reference flux inconsistent"}
            continue
        dm = -2.5 * math.log10((F0 + fb) / (F0 + fa))
        sig = 1.0857 * math.hypot(ea, eb) / (F0 + fa)
        bands[b] = {"dm": round(dm, 3), "sig": round(sig, 3), "nA": int(A.sum()), "nB": int(B.sum())}
        verdicts.append((dm, sig))
    if not verdicts:
        return "unknown", "no usable band near both visits", bands
    big = [(d, e) for d, e in verdicts if abs(d) >= 0.10 and abs(d) >= 3 * e]
    contra = bool(big) and any(np.sign(d) == -np.sign(big[0][0]) and abs(d) >= 3 * e for d, e in verdicts)
    if big and not contra:
        return "changed", f"|dm| up to {max(abs(d) for d, _ in big):.2f} mag", bands
    if all(abs(d) < 0.05 and 3 * e < 0.10 for d, e in verdicts):
        return "steady", "all bands |dm| < 0.05", bands
    return "unknown", "small or noisy change", bands


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--cache", default="data_cache")
    ap.add_argument("--lc-dir", default=os.path.join("eval", "atlas_lc"))
    ap.add_argument("--out", default=answer_key.CHANGE_LABELS)
    a = ap.parse_args(argv)
    stars = key_stars(a.cache)
    token = os.environ.get("ATLAS_API_TOKEN")
    if token:
        path = fetch(stars, a.lc_dir, token)
    else:
        print("ATLAS_API_TOKEN not set: using cached light curves only")
        path = lambda s: os.path.join(a.lc_dir, re.sub(r"[^A-Za-z0-9_.+-]", "_", f"{s['field']}__{s['name']}") + ".txt")
    out = []
    for s in stars:
        p = path(s)
        lab, why, bands = ("unknown", "not fetched", {}) if not os.path.exists(p) else label(s, open(p).read())
        out.append({k: s[k] for k in ("field", "name", "ra", "dec", "mjd_a", "mjd_b")} |
                   {"label": lab, "why": why, "bands": bands})
    with open(a.out, "w") as f:
        json.dump({"generated_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                   "source": "ATLAS forced photometry (fallingstar-data.com/forcedphot)",
                   "rule": "changed |dm|>=0.10 mag at >=3 sigma; steady |dm|<0.05; else unknown",
                   "stars": out}, f, indent=1)
    from collections import Counter
    print(Counter(r["label"] for r in out), "->", a.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
