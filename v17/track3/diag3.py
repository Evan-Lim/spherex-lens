import json, glob, os, sys, warnings; warnings.filterwarnings("ignore")
import build3 as B, t3common as T
from t3common import np
from spherexlens.eval import harness
rows = []
for sp in sorted(glob.glob(sys.argv[1])):
    s = json.load(open(sp)); name = s["name"]
    field = harness.load_field(B.FIELDS, name)
    eps = sorted(field["epoch_mjd"]); ea, eb = eps[0], eps[-1]
    ctx = harness.run_pair(field, ea, eb, sigma=B.SIGMA, rng=np.random.default_rng(0))
    S = ctx["S"]; w = field["wcs"]
    for e, sign in ((ea, 1), (eb, -1)):
        for q in s["asteroids"].get(str(e), []):
            x, y = w.world_to_pixel_values(q["ra"], q["dec"]); xi, yi = int(round(float(x))), int(round(float(y)))
            if not (5 <= xi < S.shape[1] - 5 and 5 <= yi < S.shape[0] - 5): continue
            box = S[yi - 4:yi + 5, xi - 4:xi + 5] * sign
            rows.append((name, e == ea, q["designation"][:22], q["v_mag"], round(float(np.nanmax(box)), 1), s["band"]))
for r in sorted(rows, key=lambda r: r[3]): print(r)
json.dump(rows, open("cache/diag_" + os.path.basename(sys.argv[1]).replace("*", "all") + ".json", "w"))
