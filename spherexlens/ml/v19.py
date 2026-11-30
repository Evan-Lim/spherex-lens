"""
v19 real/bogus serving (the default model, rb-v19-2026.11.30; card: ml/MODEL_CARD.md):
v18's 61 inputs + the 11 v19 features (spherexlens/ml/v19feat.py: wavelength mismatch at the
detection, local noise, mover shape, bright-star halo) + 6 red/blue stack inputs (stack_vectors),
of which the bundle's ``used_columns`` are scored by the same experts + judge structure
(v18.predict / v18.explain work for any input width).  The bundle carries its own tiers
(candidate 0.755, review 0.5).  Needs config.DETECTION_STACKS = "all,blue,red".

The v19 features read the difference map S of each detection's OWN epoch pair (as in
training), via the same per-pair maps v18 uses, and the exposure files of the two epochs
(ctx["groups"], or ctx["sources"] + ctx["epochs"] as the website's enrich context has them).
"""
import numpy as np

from spherexlens.ml import imagefeat as V16
from spherexlens.ml import v18, v19feat

N_V18 = 61


def groups_from_ctx(ctx):
    """{epoch: [{"path": file}, ...]} from the context."""
    if ctx.get("groups"):
        return ctx["groups"]
    g = {}
    for s, e in zip(ctx.get("sources") or [], ctx.get("epochs") or []):
        p = s if isinstance(s, str) else (s.get("path") if isinstance(s, dict) else None)
        if p:
            g.setdefault(e, []).append({"path": p})
    return g


def vectors(detections, ctx):
    """(F [n, 61 + 11], on_star).  Detections v18 cannot measure stay all-NaN."""
    F18, on_star = v18.vectors(detections, ctx)
    n = len(detections)
    X = np.full((n, len(v19feat.NAMES)), np.nan, np.float32)
    groups = groups_from_ctx(ctx)
    by_pair = {}
    for i, d in enumerate(detections):
        if np.all(np.isnan(F18[i])):
            continue
        pr = V16._pair_of(d, ctx)
        if pr is not None:
            by_pair.setdefault(tuple(pr), []).append(i)
    for (ea, eb), idx in by_pair.items():
        try:
            P = V16._pair_setup(ctx, detections[idx[0]], ea, eb)
            pctx = dict(ctx, S=P["S"])
            X[idx] = v19feat.extra([detections[i] for i in idx], pctx, groups, ea, eb)
        except Exception:
            continue
    return np.column_stack([F18, X]).astype(np.float32), on_star


STACK_NAMES = ("s_all", "s_blue", "s_red", "from_blue", "from_red", "red_blue_contrast")


def stack_vectors(detections):
    """Red/blue stack inputs (spherexlens/stacks.py): S of each stack at the detection, which stack
    found it, and (red - blue) / (|red| + |blue|).  Same definition as the training (train21)."""
    out = np.full((len(detections), len(STACK_NAMES)), np.nan, np.float32)
    for i, d in enumerate(detections):
        s = d.get("stack_s") or {}
        a, b, r = (float(s[k]) if s.get(k) is not None else np.nan for k in ("all", "blue", "red"))
        st = d.get("stack", "all")
        c = (r - b) / (abs(r) + abs(b)) if np.isfinite(r) and np.isfinite(b) and (abs(r) + abs(b)) > 0 else np.nan
        out[i] = (a, b, r, float(st == "blue"), float(st == "red"), c)
    return out


predict = v18.predict
explain = v18.explain
tier = v18.tier
