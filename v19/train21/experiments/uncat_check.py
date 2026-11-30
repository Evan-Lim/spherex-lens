"""Uncatalogued changes (out/extra_uncat.json), scored out of fold: share of stars found, v18 vs a tag (at its fair cut)."""
import os as _os, sys as _sys; _sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))  # run from experiments/: modules and data live in train21/
import json, sys, numpy as np
TAG = sys.argv[1] if len(sys.argv) > 1 else "cand22nc"
E = json.load(open("out/extra_uncat.json")); pe = np.load(f"results/{TAG}_extra.npy")
cut = json.load(open(f"results/{TAG}_fair.json"))["cand_same_steady_flags"]["cut"]
p18 = np.array([r["p"] if r["p"] is not None else np.nan for r in E], float)
def stars(q, c, m=None):
    d = {}
    for i, (r, v) in enumerate(zip(E, q)):
        if m is not None and not m[i]: continue
        d[r["star_uid"]] = d.get(r["star_uid"], False) or bool(np.nan_to_num(v, nan=-1) >= c)
    return sum(d.values()), len(d)
print(f"{TAG}: uncatalogued changed stars found  v18 @0.5 {stars(p18, .5)}   {TAG} @{cut} {stars(pe, cut)}")
snr = np.array([r["snr"] for r in E])
for lo, hi in ((0, 20), (20, 60), (60, 1e9)):
    m = (snr >= lo) & (snr < hi)
    print(f"  S/N {lo}-{hi}: v18 {stars(p18, .5, m)}  {TAG} {stars(pe, cut, m)}")
gc = np.array([r["patch"].startswith("GC_") for r in E])
print("  in GC fields:", "v18", stars(p18, .5, gc), TAG, stars(pe, cut, gc), "| elsewhere: v18", stars(p18, .5, ~gc), TAG, stars(pe, cut, ~gc))
