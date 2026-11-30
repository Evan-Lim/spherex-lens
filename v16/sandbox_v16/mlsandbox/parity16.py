import os, sys, numpy as np
os.environ["CTXFEAT"] = "1"; os.environ["COLFEAT"] = "1"
import build_realexam3 as R3
from build_realexam3 import harness, SIGMA
import v4, physics as PH, physics2 as P2
from spherexlens.ml import v16 as M
R3.NEW_CACHE = os.path.join(R3.SB, "astcache")
for t in sys.argv[1:]:
    d = np.load(f"realexam_ast_no19_k/{t}.npz")
    f = harness.load_field(R3.NEW_CACHE, t)
    ea, eb = R3.pairs_for(f)[0]
    ctx = harness.run_pair(f, ea, eb, sigma=SIGMA, rng=np.random.default_rng(9000 + sum(map(ord, t)) % 1000))
    dets = ctx["detections"]
    for q in dets:
        p = harness.detection_position(q); ra, dec = f["wcs"].pixel_to_world_values(float(p[1]), float(p[0])); q["ra"], q["dec"] = float(ra), float(dec)
    X, J = M.vectors(dets, ctx)
    Xd = np.concatenate([d["X"], v4.derived(d["stamps"]), PH.physics(d["stamps"])], 1)
    ref = np.column_stack([Xd[:, M.COLS], P2.physics2(d["stamps"]), d["CF"], d["COL"]])
    n = min(len(X), len(ref))
    diff = np.abs(np.nan_to_num(X[:n], nan=-999) - np.nan_to_num(ref[:n], nan=-999))
    rel = diff / (np.abs(np.nan_to_num(ref[:n])) + 1e-3)
    bad = (rel > 1e-3).any(0)
    print(t, "detections", len(dets), "stored", len(ref), "| columns differing:", [i for i in np.where(bad)[0]], "max rel diff", float(rel.max()))
