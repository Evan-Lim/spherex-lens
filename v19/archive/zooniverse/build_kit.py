"""Build the SPHEREx-Lens Zooniverse pilot kit (v19 data source L2 / business problem 6).

Stratified, BLIND sample of ~380 real detections rendered as BEFORE | AFTER | DIFFERENCE images, plus a
Zooniverse manifest whose metadata columns start with '#' (hidden from volunteers). Gold strata (known asteroids,
known changing stars, steady stars, real glitches) measure volunteer accuracy; the unknown strata are the
questions we need answered (unexplained flags, D4, the review band, ML-flagged unlabelled stars).
Nothing is uploaded: the user creates the project and runs upload_subjects.py with their own login.
  python build_kit.py"""
import csv, glob, json, os
import numpy as np
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt

HERE = os.path.dirname(os.path.abspath(__file__))
IMG = os.path.join(HERE, "subjects"); os.makedirs(IMG, exist_ok=True)
T4 = r"C:/Users/User/spherex-ml/v18/track4/realexam8"; T5 = r"C:/Users/User/spherex-ml/v18/track5/astexam8"
V18 = r"C:/Users/User/spherex-ml/v18"; V17 = r"C:/Users/User/spherex-ml/v17/results"
HI = {"overflow", "bloom", "streak", "cold", "snowball", "bright_star_residual"}
rng = np.random.default_rng(20261125)


def load_stack(d, keys):
    out = {k: [] for k in keys}; stamps = []; field = []
    for p in sorted(glob.glob(os.path.join(d, "*.npz"))):
        z = np.load(p, allow_pickle=True); n = len(z["y"])
        if n == 0: continue
        for k in keys: out[k].append(z[k] if z[k].shape[:1] == (n,) else np.array([z[k]] * n))
        stamps.append(z["stamps"]); field += [os.path.basename(p)[:-4]] * n
    out = {k: np.concatenate(v) for k, v in out.items()}; out["stamps"] = np.concatenate(stamps); out["field"] = np.array(field)
    return out


def render(st, path):
    """st: (4,21,21) asinh-scaled stamps (epoch A, epoch B, difference, significance)."""
    a, b, d = [np.asarray(st[i], np.float32) for i in range(3)]
    lo, hi = np.percentile(np.r_[a.ravel(), b.ravel()], [1, 99.7]); m = max(np.percentile(np.abs(d), 99.5), 1e-3)
    fig, ax = plt.subplots(1, 3, figsize=(7.5, 2.9), dpi=100)
    for k, (img, title, kw) in enumerate([(a, "BEFORE", dict(cmap="gray", vmin=lo, vmax=hi)),
                                           (b, "AFTER", dict(cmap="gray", vmin=lo, vmax=hi)),
                                           (d, "DIFFERENCE (after - before)", dict(cmap="RdBu_r", vmin=-m, vmax=m))]):
        ax[k].imshow(img, origin="lower", interpolation="nearest", **kw)
        for x0, x1, y0, y1 in [(10, 10, 2, 6), (10, 10, 14, 18), (2, 6, 10, 10), (14, 18, 10, 10)]:  # centre ticks
            ax[k].plot([x0, x1], [y0, y1], color="#f5b700", lw=1.4)
        ax[k].set_title(title, fontsize=9); ax[k].set_xticks([]); ax[k].set_yticks([])
    fig.tight_layout(); fig.savefig(path, facecolor="white"); plt.close(fig)


def pick(mask, n):
    idx = np.where(mask)[0]
    return rng.choice(idx, min(n, len(idx)), replace=False) if len(idx) else idx


def main():
    thr = json.load(open(os.path.join(V18, "v18_thresholds.json")))["asteroid_head_thresholds"]
    oof = np.load(os.path.join(V18, "ast_head_oof.npz"), allow_pickle=True)
    A = load_stack(T5, ["src", "detector", "glitch_type", "glitch_rule", "vmag", "kind"])
    p = oof["v18_real+sim+unlneg"]; assert len(p) == len(A["src"])
    src = A["src"]; det = A["detector"]
    hig = (src == 50) & (np.isin(A["glitch_type"], list(HI)) | (np.char.find(A["glitch_rule"].astype(str), "b") >= 0))
    unl = (src == 25) | ((src == 50) & ~hig)
    pub = p >= thr["public_0.25_per_field"]; rev = (p >= thr["review_1.7_per_field"]) & ~pub
    V = load_stack(T4, ["label4", "star_uid"])
    pv = np.load(os.path.join(V17, "v18_var_oof.npz"))["judge_p"][-len(V["label4"]):]
    lab = V["label4"]
    one_per_star = lambda m: np.array([np.where(m & (V["star_uid"] == s))[0][0] for s in np.unique(V["star_uid"][m])], int)
    strata = [  # name, source, indices, expected answer for gold (None = unknown)
        ("A1_known_asteroid_public", "ast", pick(pub & (src == 20), 60), "moving_or_new"),
        ("A2_unexplained_public_D4", "ast", pick(pub & unl & (det == 4), 60), None),
        ("A3_unexplained_public_other", "ast", pick(pub & unl & (det != 4), 60), None),
        ("A4_review_band", "ast", pick(rev, 60), None),
        ("A5_low_score_unlabelled", "ast", pick(unl & ~pub & ~rev, 20), "nothing"),
        ("G1_real_glitch_highconf", "ast", pick(hig, 30), "artefact"),
        ("V1_changed_star", "var", rng.permutation(one_per_star(lab == "changed_real"))[:40], "star_changed"),
        ("V2_steady_or_quiet_star", "var", pick(np.isin(lab, ["steady", "catalogued_quiet"]), 30), "nothing"),
        ("V3_unlabelled_ml_flagged", "var", pick(np.isin(lab, ["grey_zone", "none"]) & (pv >= 0.5), 20), None),
    ]
    rows = []
    for name, s, idx, truth in strata:
        for i in idx:
            rows.append(dict(stratum=name, source=s, i=int(i), truth=truth or "unknown"))
    order = rng.permutation(len(rows))
    with open(os.path.join(HERE, "manifest.csv"), "w", newline="") as fh, \
         open(os.path.join(HERE, "key_private.csv"), "w", newline="") as fk:
        w = csv.writer(fh); w.writerow(["image", "#subject_id"])          # blind: truth/strata only in key_private.csv
        k = csv.writer(fk); k.writerow(["subject_id", "stratum", "source", "row_index", "field", "truth", "model_score", "detector_or_label"])
        for n, j in enumerate(order):
            r = rows[j]; sid = f"SLX{n:04d}"; fn = f"{sid}.png"
            if r["source"] == "ast":
                st = A["stamps"][r["i"]]; score = float(p[r["i"]]); fld = A["field"][r["i"]]; extra = f"D{int(det[r['i']])}"
            else:
                st = V["stamps"][r["i"]]; score = float(pv[r["i"]]); fld = V["field"][r["i"]]; extra = str(lab[r["i"]])
            render(st, os.path.join(IMG, fn))
            w.writerow([fn, sid])
            k.writerow([sid, r["stratum"], r["source"], r["i"], fld, r["truth"], round(score, 4), extra])
    counts = {}
    for r in rows: counts[r["stratum"]] = counts.get(r["stratum"], 0) + 1
    json.dump({"n_subjects": len(rows), "per_stratum": counts}, open(os.path.join(HERE, "kit_summary.json"), "w"), indent=1)
    print(len(rows), counts)


if __name__ == "__main__":
    main()
