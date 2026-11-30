"""Shared data loading + evaluation for the sandbox experiments."""
import glob
import json
import os

import numpy as np
from sklearn.metrics import average_precision_score, brier_score_loss, roc_auc_score

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")
RES = os.path.join(HERE, "results")
os.makedirs(RES, exist_ok=True)

SRC = {"inj": 0, "null_fld": 1, "fakemove": 2, "null_band": 3,
       "sky_mover": 4, "sky_variable": 5, "prod": 6, "inj_wrongkind": 7}
SRC_NAME = {v: k for k, v in SRC.items()}
KIND_NAME = {0: "dipole", 1: "monopole", 2: "monopole_negative", 3: "other"}
FEATURE_NAMES = ("snr", "snr_minus", "fwhm_ratio", "ellipticity", "psf_chi2",
                 "dipole_symmetry", "dipole_sep_px", "kind_dipole", "kind_monopole",
                 "kind_monopole_negative", "bright_star_dist_arcsec", "bright_star_gmag",
                 "masked_frac", "noise_ratio", "exposure_quality", "n_pairs_seen",
                 "colour_cross_detector", "spec_ch4", "spec_h2o", "spec_nir_slope",
                 "abs_ecl_lat_deg", "asteroid_match")
SEED = 20261114


def load(include_band_null=True):
    parts = []
    for p in sorted(glob.glob(os.path.join(DATA, "*.npz"))):
        d = np.load(p)
        n = len(d["y"])
        parts.append(dict(X=d["X"], stamps=d["stamps"], y=d["y"], kind=d["kind"],
                          src=d["src"], snr=d["inj_snr"], extra=d["extra"],
                          field=np.array([os.path.basename(p)[:-4]] * n)))
    out = {k: np.concatenate([p[k] for p in parts]) for k in parts[0]}
    if not include_band_null:
        keep = out["src"] != SRC["null_band"]
        out = {k: v[keep] for k, v in out.items()}
    return out


def split_fields(fields, n_test=4, seed=SEED):
    """Same locked test fields for every experiment."""
    u = np.array(sorted(set(fields)))
    rng = np.random.default_rng(seed)
    test = set(rng.choice(u, n_test, replace=False).tolist())
    return sorted(set(u) - test), sorted(test)


def trainable(d):
    """Labelled, not test-only real-sky rows."""
    return (d["y"] >= 0) & ~np.isin(d["src"], [SRC["sky_mover"], SRC["sky_variable"]])


def _safe(fn, y, p):
    try:
        return float(fn(y, p)) if len(np.unique(y)) == 2 else None
    except Exception:
        return None


def precision_at_recall(y, p, target=0.9):
    order = np.argsort(-p)
    ys = y[order]
    tp = np.cumsum(ys)
    rec = tp / max(ys.sum(), 1)
    prec = tp / np.arange(1, len(ys) + 1)
    ok = rec >= target
    return float(prec[ok].max()) if ok.any() else None


def ece(y, p, bins=10):
    edges = np.linspace(0, 1, bins + 1)
    e = 0.0
    for a, b in zip(edges[:-1], edges[1:]):
        m = (p >= a) & (p < b if b < 1 else p <= b)
        if m.any():
            e += m.mean() * abs(p[m].mean() - y[m].mean())
    return float(e)


def report(y, p, kind, src, thr=0.5):
    """Overall + per kind + the fake-mover false-positive rate."""
    y = np.asarray(y).astype(int)
    p = np.asarray(p, float)
    pred = p >= thr

    def block(m):
        if m.sum() == 0:
            return None
        yy, pp, pr = y[m], p[m], pred[m]
        tp = int((pr & (yy == 1)).sum()); fp = int((pr & (yy == 0)).sum())
        fn = int((~pr & (yy == 1)).sum()); tn = int((~pr & (yy == 0)).sum())
        return {"n": int(m.sum()), "n_real": int(yy.sum()),
                "precision": tp / max(tp + fp, 1), "recall": tp / max(tp + fn, 1),
                "accuracy": (tp + tn) / max(len(yy), 1),
                "pr_auc": _safe(average_precision_score, yy, pp),
                "roc_auc": _safe(roc_auc_score, yy, pp),
                "prec_at_rec90": precision_at_recall(yy, pp, 0.9) if yy.sum() else None,
                "brier": float(brier_score_loss(yy, pp)), "ece": ece(yy, pp)}

    out = {"overall": block(np.ones_like(y, bool))}
    for k, name in KIND_NAME.items():
        b = block(kind == k)
        if b:
            out[name] = b
    fm = src == SRC["fakemove"]
    out["fakemove_false_positive_rate"] = float(pred[fm].mean()) if fm.any() else None
    nf = src == SRC["null_fld"]
    out["null_false_positive_rate"] = float(pred[nf].mean()) if nf.any() else None
    return out


def short(r):
    """One line per model for the leaderboard."""
    def g(k, m):
        b = r.get(k) or {}
        v = b.get(m)
        return f"{v:.3f}" if isinstance(v, float) else "  -  "
    fm = r.get("fakemove_false_positive_rate")
    return (f"PR-AUC all {g('overall','pr_auc')} | dipole {g('dipole','pr_auc')} "
            f"bright {g('monopole','pr_auc')} fade {g('monopole_negative','pr_auc')} | "
            f"P@R90 {g('overall','prec_at_rec90')} | acc {g('overall','accuracy')} | "
            f"fake-mover FP {fm:.3f} | ECE {g('overall','ece')}" if fm is not None else "")


def save(name, obj):
    with open(os.path.join(RES, f"{name}.json"), "w") as f:
        json.dump(obj, f, indent=1, default=float)
