"""Track 5 common setup.  Reuses Track 3 helpers (t3common, sbq, plan3, select3, build3) READ-ONLY,
but redirects all caches/logs/outputs into track5.  Track 3 caches are consulted read-only first."""
import json
import math
import os
import sys
import time
import hashlib

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))         # track5/
ROOT = os.path.dirname(HERE)
T3 = os.path.join(ROOT, "v17", "track3")
CACHE = os.path.join(HERE, "cache")
LOGS = os.path.join(HERE, "logs")
for d in (CACHE, LOGS):
    os.makedirs(d, exist_ok=True)
if T3 not in sys.path:
    sys.path.insert(0, T3)
os.environ.setdefault("SPHEREX_CACHE", os.path.join(CACHE, "repo_cache"))
os.makedirs(os.environ["SPHEREX_CACHE"], exist_ok=True)

import t3common as T      # noqa: E402  (also puts repo_v16 on sys.path)
from t3common import np   # noqa: E402

# Track 3 logs into its own dir; send it to track5 instead.
T.HERE_ORIG = T.HERE


def log(name, msg):
    with open(os.path.join(LOGS, name), "a", encoding="utf8") as f:
        f.write(time.strftime("%Y-%m-%dT%H:%M:%S ") + msg + "\n")


T.log = log
jdump = T.jdump
sep = T.sep
get = T.get

# Real FLAGS planes (MSKN* keywords of a full level-2 frame FLAGS header, l2b-v27; cache/flag_bits.json)
FLAG_PLANES = {0: "TRANSIENT", 1: "OVERFLOW", 2: "SUR_ERROR", 4: "PHANTOM", 5: "REFERENCE", 6: "NONFUNC", 7: "DICHROIC",
               9: "MISSING_DATA", 10: "HOT", 11: "COLD", 12: "FULLSAMPLE", 14: "PHANMISS", 15: "NONLINEAR",
               17: "PERSIST", 19: "OUTLIER", 20: "CROSSTALK", 21: "SOURCE", 22: "GHOST", 23: "GHOST_FPA",
               24: "GHOST_EXT", 25: "STREAK", 26: "BLOOM", 27: "SNOWBALL", 28: "HALO"}
# Instrument-artefact planes used by the glitch rule (a).  NOT: OUTLIER 19 (real movers), SOURCE 21,
# FULLSAMPLE 12 (informational), DICHROIC 7 (throughput), NONLINEAR 15 (bright-source regime), REFERENCE 5.
# Priority order decides glitch_type when several planes are set in the core.
ARTEFACT_PRIORITY = [
    (1, "overflow"), (9, "missing"), (2, "sur_error"), (6, "nonfunc"), (10, "hot"), (11, "cold"),
    (4, "phantom"), (14, "phantom"), (17, "persistence"), (22, "ghost"), (23, "ghost"), (24, "ghost"),
    (20, "crosstalk"), (25, "streak"), (26, "bloom"), (27, "snowball"), (28, "halo"), (0, "transient"),
]
ARTEFACT_MASK = 0
for _b, _ in ARTEFACT_PRIORITY:
    ARTEFACT_MASK |= (1 << _b)

SRC5 = {"glitch": 50,
        "sim_asteroid": 60, "sim_cosmic": 61, "sim_star_residual": 62, "sim_persistence": 63, "sim_hotcluster": 64}


def sb_cache_path(params):
    key = hashlib.md5(json.dumps(params, sort_keys=True).encode()).hexdigest()
    for base in (CACHE, os.path.join(T3, "cache")):
        p = os.path.join(base, "sbident", key + ".json")
        if os.path.exists(p):
            return p, True
    return os.path.join(CACHE, "sbident", key + ".json"), False


def status_update(**kw):
    p = os.path.join(HERE, "status.json")
    s = json.load(open(p)) if os.path.exists(p) else {"track": 5, "milestones": {}}
    for k, v in kw.items():
        if k == "milestones":
            s.setdefault("milestones", {}).update(v)
        else:
            s[k] = v
    s["updated"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    jdump(s, p)

# glitch types whose rule-(a) rate among eligible detections is far above the chance rate at random positions
# (summary.json glitch_rule_a_chance: overflow 0.92, bloom 1.0, streak 0.86, cold/snowball ~1); halo, sur_error,
# persistence, nonfunc, crosstalk are at the chance level in single exposures -> glitch_conf "low"
GLITCH_HIGH_TYPES = {"overflow", "bloom", "streak", "snowball", "cold", "hot", "missing", "ghost", "bright_star_residual"}


def glitch_conf(gtype, grule):
    if not gtype:
        return ""
    if "b" in grule or gtype in GLITCH_HIGH_TYPES:
        return "high"
    return "low"
