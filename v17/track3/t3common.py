"""Shared setup for Track 3 (astexam7).  Imports the exec-plan-v1 pipeline snapshot READ-ONLY."""
import json
import math
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = r"C:\Users\User\spherex-ml\v16\repo_v16"
CACHE = os.path.join(HERE, "cache")
os.makedirs(CACHE, exist_ok=True)
os.environ.setdefault("SPHEREX_SNAPSHOT_READS", "false")
os.environ.setdefault("SPHEREX_ML_FEATURE_CACHE", "0")
os.environ.setdefault("SPHEREX_ARCHIVE_CACHE", "false")
os.environ.setdefault("SPHEREX_CATALOG_PARQUET", "false")
os.environ.setdefault("SPHEREX_CACHE", os.path.join(CACHE, "repo_cache"))
os.makedirs(os.environ["SPHEREX_CACHE"], exist_ok=True)
if REPO not in sys.path:
    sys.path.insert(0, REPO)

import numpy as np            # noqa: E402
import requests               # noqa: E402

SRC = {"asteroid": 20, "gaia_var": 21, "vsx": 22, "unknown": 25, "steady_star": 26,
       "asteroid_uncertain": 27, "asteroid_toofaint": 28}
KIND_CODE = {"dipole": 0, "monopole": 1, "monopole_negative": 2}
AST_VMAX = 20.5
MATCH_ARCSEC = 12.3          # ~2 SPHEREx pixels (6.15")


def sep(ra1, dec1, ra2, dec2):
    c = math.cos(math.radians(dec1))
    return math.hypot(((ra1 - ra2 + 180) % 360 - 180) * c, dec1 - dec2) * 3600.0


def get(url, params=None, timeout=120, tries=6, backoff=10, stream=False, data=None):
    last = None
    for k in range(tries):
        try:
            if data is not None:
                r = requests.post(url, data=data, timeout=timeout)
            else:
                r = requests.get(url, params=params, timeout=timeout, stream=stream)
            if r.status_code == 200:
                return r
            last = f"HTTP {r.status_code}"
            if r.status_code in (400, 404):
                break
        except Exception as e:  # noqa: BLE001
            last = f"{type(e).__name__}: {e}"
        log("outages.log", f"{url} try {k + 1}: {last}")
        time.sleep(backoff * (2 ** k))
    raise RuntimeError(f"{url}: {last}")


def log(name, msg):
    with open(os.path.join(HERE, name), "a", encoding="utf8") as f:
        f.write(time.strftime("%Y-%m-%dT%H:%M:%S ") + msg + "\n")


def jdump(obj, path):
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(obj, f)
    os.replace(tmp, path)
