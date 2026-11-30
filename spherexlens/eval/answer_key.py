"""
spherexlens.eval.answer_key  (Phase 4.3)
Real-sky positives from each field's own catalogues.

* high_pm_star  -- Gaia stars (G <= ANSWER_KEY_GAIA_GMAG_MAX) whose catalogued
                   motion moves them >= ANSWER_KEY_MIN_DISPLACEMENT_ARCSEC (one
                   native SPHEREx pixel) between the two epochs.  Recovered when
                   a "dipole" has its positive lobe within ANSWER_KEY_MATCH_PX of
                   the star's epoch-B position (or its negative lobe at epoch A).
* vsx_variable  -- VSX variables with catalogued amplitude
                   >= ANSWER_KEY_VSX_AMPLITUDE_MIN and brightest magnitude
                   <= ANSWER_KEY_VSX_MAG_MAX.  Recovered by any non-dipole
                   detection within ANSWER_KEY_MATCH_PX.  NB: a catalogued
                   variable need not have changed between two given epochs, so
                   this recall is a lower bound on the pipeline's sensitivity.
* asteroid      -- detections the asteroid enricher matched to a known object
                   (``asteroid.status == "match"``).  They are positives by
                   construction (recall 1 among themselves); they are counted
                   here and used as ML labels.

Pure functions; no module-level app import.
"""
import json
import math
import os

import numpy as np

import config
from catalog_tools import CATALOG_EPOCH_MJD, harmonise_motions, propagate, source_pm, vsx_amplitude
from spherexlens.eval import harness


def _inside(x, y, npix, valid=None, margin=None):
    margin = config.EVAL_EDGE_MARGIN_PX if margin is None else margin
    if not (margin <= x < npix - margin and margin <= y < npix - margin):
        return False
    if valid is not None and not valid[int(round(y)), int(round(x))]:
        return False
    return True


CHANGE_LABELS = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                             "eval", "answer_key_changes.json")
_CHANGES = {}


def change_labels(path=None):
    """{(field, VSX name): {"label": changed|steady|unknown, "mjd_a", "mjd_b", ...}} measured with
    light curves taken during the SPHEREx visits (ATLAS forced photometry; see
    scripts/answer_key_changes.py).  Empty when the file is absent (audit P8)."""
    path = path or CHANGE_LABELS
    if path not in _CHANGES:
        try:
            with open(path) as f:
                rows = json.load(f).get("stars") or []
        except (OSError, ValueError):
            rows = []
        _CHANGES[path] = {(r["field"], r["name"]): r for r in rows if r.get("field") and r.get("name")}
    return _CHANGES[path]


def _change_label(field, name, mjd_a, mjd_b, labels):
    """The measured label for this star IF it was measured for these same visits (+-10 d)."""
    r = labels.get((field, name)) if field and name else None
    if not r or mjd_a is None or mjd_b is None:
        return "unknown"
    if abs(r.get("mjd_a", 0) - mjd_a) > 10 or abs(r.get("mjd_b", 0) - mjd_b) > 10:
        return "unknown"
    return r.get("label") or "unknown"


def _ring_usable(x, y, npix, valid, r_in=3.0, r_out=8.0, min_frac=0.5):
    """A saturating mover (Barnard's Star) has its core masked, but the pipeline finds it
    from the PSF wings (step4_triage "bright_is_mover").  Count it when the ring around
    it is mostly usable instead of requiring the masked core pixel itself (audit P7)."""
    margin = config.EVAL_EDGE_MARGIN_PX
    if not (margin <= x < npix - margin and margin <= y < npix - margin):
        return False
    if valid is None:
        return True
    yy, xx = np.mgrid[0:valid.shape[0], 0:valid.shape[1]]
    r = np.hypot(xx - x, yy - y)
    ring = (r >= r_in) & (r <= r_out)
    return bool(ring.any()) and float(valid[ring].mean()) >= min_frac


def _target_mover(target, mjd_a, mjd_b, wcs, npix, valid):
    """The field's own target as a high-PM answer-key object, from its stored motion.

    Some of the best real movers are not usable in Gaia (WISE 0855 is not in it; Epsilon
    Indi B is faint there but bright in the infrared), so the field's own motion record
    (step1_ingest.TARGETS: position at pos_epoch + pm) is used too (audit P7)."""
    if not target or not (target.get("pm_ra") or target.get("pm_dec")):
        return None
    pm = (float(target.get("pm_ra") or 0.0), float(target.get("pm_dec") or 0.0))
    dt = (mjd_b - mjd_a) / 365.25
    disp = math.hypot(*pm) * dt / 1e3
    if disp < config.ANSWER_KEY_MIN_DISPLACEMENT_ARCSEC:
        return None
    ref_mjd = (float(target.get("pos_epoch") or 2016.0) - 2000.0) * 365.25 + 51544.5
    a = propagate(target["ra"], target["dec"], pm[0], pm[1], (mjd_a - ref_mjd) / 365.25)
    b = propagate(target["ra"], target["dec"], pm[0], pm[1], (mjd_b - ref_mjd) / 365.25)
    try:
        xa, ya = (float(v) for v in wcs.world_to_pixel_values(*a))
        xb, yb = (float(v) for v in wcs.world_to_pixel_values(*b))
    except Exception:
        return None
    if not (_ring_usable(xa, ya, npix, valid) and _ring_usable(xb, yb, npix, valid)):
        return None
    return {"class": "high_pm_star", "name": target.get("common") or "target", "mag": None,
            "ra": b[0], "dec": b[1], "x_a": xa, "y_a": ya, "x_b": xb, "y_b": yb,
            "displacement_arcsec": round(disp, 2), "source": "target"}


def build_answer_key(catalogs, mjd_a, mjd_b, wcs, npix, valid=None, target=None, field=None,
                     changes=None):
    """List of answer-key objects for one epoch pair.  target: the field's own record
    (meta["meta"]: ra, dec, pm_ra, pm_dec, pos_epoch), added as a mover when it moves.
    field + changes (default: change_labels()) label each VSX variable changed / steady /
    unknown between these two visits."""
    changes = change_labels() if changes is None else changes
    key = []
    if mjd_a and mjd_b and mjd_b > mjd_a:
        t = _target_mover(target, mjd_a, mjd_b, wcs, npix, valid)
        if t is not None:
            key.append(t)
    if not catalogs:
        return key
    if mjd_a and mjd_b and mjd_b > mjd_a:
        dt = (mjd_b - mjd_a) / 365.25
        cats = harmonise_motions(catalogs)
        for s in cats.get("gaia") or []:
            g = s.get("gmag")
            if g is None or g > config.ANSWER_KEY_GAIA_GMAG_MAX:
                continue
            pm = source_pm("gaia", s)
            if pm is None:
                continue
            disp = math.hypot(*pm) * dt / 1e3
            if disp < config.ANSWER_KEY_MIN_DISPLACEMENT_ARCSEC:
                continue
            ref = CATALOG_EPOCH_MJD["gaia"]
            a = propagate(s["ra"], s["dec"], pm[0], pm[1], (mjd_a - ref) / 365.25)
            b = propagate(s["ra"], s["dec"], pm[0], pm[1], (mjd_b - ref) / 365.25)
            try:
                xa, ya = (float(v) for v in wcs.world_to_pixel_values(*a))
                xb, yb = (float(v) for v in wcs.world_to_pixel_values(*b))
            except Exception:
                continue
            if not (_ring_usable(xa, ya, npix, valid) and _ring_usable(xb, yb, npix, valid)):
                continue
            if any(math.hypot(k["x_b"] - xb, k["y_b"] - yb) < 1.0 for k in key):
                continue                                  # already in as the field's target
            key.append({"class": "high_pm_star", "name": s.get("source_id"),
                        "mag": g, "ra": b[0], "dec": b[1], "x_a": xa, "y_a": ya,
                        "x_b": xb, "y_b": yb, "displacement_arcsec": round(disp, 2)})
    for s in catalogs.get("vsx") or []:
        try:
            amp, _ = vsx_amplitude(s)
        except Exception:
            amp = None
        bright = s.get("max")
        if amp is None or amp < config.ANSWER_KEY_VSX_AMPLITUDE_MIN:
            continue
        if bright is None or float(bright) > config.ANSWER_KEY_VSX_MAG_MAX:
            continue
        try:
            x, y = (float(v) for v in wcs.world_to_pixel_values(s["ra"], s["dec"]))
        except Exception:
            continue
        if not _inside(x, y, npix, valid):
            continue
        key.append({"class": "vsx_variable", "name": s.get("name"), "mag": bright,
                    "amplitude": amp, "ra": s["ra"], "dec": s["dec"],
                    "x_a": x, "y_a": y, "x_b": x, "y_b": y,
                    "change": _change_label(field, s.get("name"), mjd_a, mjd_b, changes)})
    return key


def _near(d, key, x, y, tol):
    p = d.get(key)
    if p is None:
        return False
    return math.hypot(float(p[1]) - x, float(p[0]) - y) <= tol


def match_object(obj, detections, tol=None):
    """The detection that recovers `obj`, or None."""
    tol = config.ANSWER_KEY_MATCH_PX if tol is None else tol
    best = None
    for d in detections:
        kind = d.get("kind")
        if obj["class"] == "high_pm_star":
            if kind != "dipole":
                continue
            ok = (_near(d, "pos_plus", obj["x_b"], obj["y_b"], tol)
                  or _near(d, "position", obj["x_b"], obj["y_b"], tol)
                  or _near(d, "pos_minus", obj["x_a"], obj["y_a"], tol)
                  or _near(d, "position_minus", obj["x_a"], obj["y_a"], tol))
        else:
            if kind == "dipole":
                continue
            p = harness.detection_position(d)
            ok = p is not None and math.hypot(p[1] - obj["x_b"], p[0] - obj["y_b"]) <= tol
        if ok and (best is None or abs(d.get("snr", 0)) > abs(best.get("snr", 0))):
            best = d
    return best


def score(key, detections, asteroid_detections=()):
    """Recall overall and by class.  Mutates key items with detected/snr."""
    for obj in key:
        m = match_object(obj, detections)
        obj["detected"] = m is not None
        obj["det_snr"] = round(float(m["snr"]), 2) if m is not None else None
        obj["_match"] = m
    for d in asteroid_detections:
        key.append({"class": "asteroid", "name": ((d.get("asteroid") or {}).get("match") or {})
                    .get("designation"), "detected": True, "_match": d,
                    "det_snr": d.get("snr")})
    return summarise([key])


def summarise(keys, seed=None, n_boot=None):
    items = [o for k in keys for o in k]
    # asteroids are positives by construction: listed per class, not in recall
    scored = [o for o in items if o["class"] != "asteroid"]
    n = len(scored)
    hits = np.array([1.0 if o["detected"] else 0.0 for o in scored])
    by_class, by_class_n = {}, {}
    for c in sorted({o["class"] for o in items}):
        sel = [o for o in items if o["class"] == c]
        by_class[c] = round(sum(o["detected"] for o in sel) / len(sel), 4)
        by_class_n[c] = len(sel)
    out = {"n": n, "n_detected": int(hits.sum()),
           "recall": round(float(hits.mean()), 4) if n else None,
           "by_class": by_class, "by_class_n": by_class_n,
           "note": "vsx recall is a lower bound (a catalogued variable need not have "
                   "changed between the two epochs); asteroids excluded from recall"}
    # variables split by whether they really changed between the two visits (audit P8)
    var = [o for o in items if o["class"] == "vsx_variable"]
    by_change = {}
    for lab in ("changed", "steady", "unknown"):
        sel = [o for o in var if (o.get("change") or "unknown") == lab]
        if sel:
            k = sum(1 for o in sel if o["detected"])
            by_change[lab] = {"n": len(sel), "n_detected": k, "recall": round(k / len(sel), 4)}
    if by_change:
        out["vsx_by_change"] = by_change
        ch = by_change.get("changed")
        out["recall_changed"] = ch["recall"] if ch else None
        out["change_source"] = ("ATLAS forced photometry (optical c/o) within 5 days of each SPHEREx "
                                "visit; changed = |dm| >= 0.10 mag at >= 3 sigma")
    if n >= 2:
        rng = np.random.default_rng(config.ML_RANDOM_SEED if seed is None else seed)
        nb = int(n_boot or config.EVAL_BOOTSTRAP)
        boots = [rng.choice(hits, n).mean() for _ in range(nb)]
        out["ci95"] = [round(float(np.percentile(boots, 2.5)), 4),
                       round(float(np.percentile(boots, 97.5)), 4)]
    return out
