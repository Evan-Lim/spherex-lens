"""Score astexam8 + glitch8 rows with the v17 asteroid/glitch head (v17/models/v17a_noM2_final.joblib) and count its
'no known source' flags (score >= 0.5 on detections with no Gaia G<=20 within 6" and no known asteroid at either epoch)
by glitch type.  Writes logs/score5.json and track5/cache/v17_scores/<file>.npy (scores, row order of the file)."""
import glob
import json
import os
import sys

import numpy as np
import joblib

import t5
sys.path.insert(0, os.path.join(t5.ROOT, "v17"))
import v17a as V          # noqa: E402

M = joblib.load(os.path.join(t5.ROOT, "v17", "models", "v17a_noM2_final.joblib"))
SC = os.path.join(t5.CACHE, "v17_scores"); os.makedirs(SC, exist_ok=True)


def score_rows(A):
    A = V.add_stamp_feats(A)
    F, names = V.block(A)
    assert M["feature_names"] == names
    P = {e: M["experts"][e].predict_proba(F)[:, 1] for e in M["experts"]}
    Xs = V.s2_inputs(F, names, P, np.arange(len(F)))
    return np.mean([m.predict_proba(Xs)[:, 1] for m in M["judges"]], 0)


def main():
    out = {}
    for tag, pat in (("astexam8", os.path.join(t5.HERE, "astexam8", "*.npz")), ("glitch8", os.path.join(t5.HERE, "glitch8", "*.npz"))):
        parts = []
        for p in sorted(glob.glob(pat)):
            z = np.load(p)
            n = len(z["y"])
            if n == 0:
                continue
            q = {k: z[k] for k in ("X", "stamps", "y", "kind", "src", "extra", "CF", "COL")}
            q["gtype"] = z["glitch_type"]
            if tag == "astexam8":
                q["nks"] = z["flux_epoch"] != -1           # passed the no-star / no-asteroid vetoes
            else:
                q["nks"] = np.isfinite(z["lbl_flag_frac"])
            q["file"] = np.array([os.path.basename(p)] * n)
            parts.append(q)
        if not parts:
            continue
        A = {k: np.concatenate([q[k] for q in parts]) for k in parts[0]}
        p = score_rows(A)
        for f in np.unique(A["file"]):
            np.save(os.path.join(SC, f"{tag}_{f[:-4]}.npy"), p[A["file"] == f])
        flag = (p >= 0.5) & A["nks"]
        by = {}
        for t in np.unique(A["gtype"][flag]):
            by[t if t else "(not a labelled glitch)"] = int((A["gtype"][flag] == t).sum())
        out[tag] = {"rows": int(len(p)), "no_known_source_rows": int(A["nks"].sum()), "flagged_no_known_source": int(flag.sum()),
                    "flagged_by_glitch_type": by,
                    "glitch_rows_scored_ge_0.5": int(((p >= 0.5) & (A["src"] == 50)).sum()), "glitch_rows": int((A["src"] == 50).sum()),
                    "asteroids_scored_ge_0.5": int(((p >= 0.5) & (A["y"] == 1)).sum()) if tag == "astexam8" else None,
                    "asteroids": int((A["y"] == 1).sum()) if tag == "astexam8" else None}
        print(tag, out[tag], flush=True)
    t5.jdump(out, os.path.join(t5.LOGS, "score5.json"))


if __name__ == "__main__":
    main()
