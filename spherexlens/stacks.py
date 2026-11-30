"""Red / blue detector stacks (audit P18).

The website co-adds all six SPHEREx detectors per epoch.  With equal weight
per detector, a change seen in only part of the 0.75-5 um range is diluted:
WISE 0855 reads S = 0.2 in the six-detector stack but 4-5 in D5 alone, and on
70 labelled real changes the all-detector stack found 44, adding a blue
(D1-D3) and a red (D4-D6) stack found 56.

This module holds what the website (app.get_dashboard) and the evaluation
(spherexlens.eval.harness) share, so both compare the same stacks:

* ``extra_stacks()``      -- names of the extra stacks switched on
                             (config.DETECTION_STACKS)
* ``subset(groups, name)``-- the exposures of one stack
* ``merge(primary, extra)``-- extra-stack detections that the all-detector
                             stack did not already find
* ``annotate(dets, smaps)``-- every detection's S in each stack
                             (``stack_s``), for triage and the model
"""
from __future__ import annotations

import numpy as np

import config

STACK_BANDS = {
    "blue": frozenset({"SPHEREx-D1", "SPHEREx-D2", "SPHEREx-D3"}),
    "red": frozenset({"SPHEREx-D4", "SPHEREx-D5", "SPHEREx-D6"}),
}
NAMES = ("all", "blue", "red")


def extra_stacks(setting=None):
    """Extra stacks to search, in a fixed order: () when only "all" is on."""
    raw = config.DETECTION_STACKS if setting is None else setting
    if isinstance(raw, str):
        raw = [s.strip().lower() for s in raw.split(",")]
    want = {s for s in raw if s}
    return tuple(n for n in ("blue", "red") if n in want)


def _band(item):
    if isinstance(item, dict):
        return item.get("band")
    return item[1]


def subset(groups, name):
    """groups {epoch: [exposure, ...]} restricted to one stack's detectors.

    Exposures are (source, band) tuples (website) or dicts with "band"
    (evaluation).  "all" returns the groups unchanged.
    """
    if name == "all":
        return groups
    keep = STACK_BANDS[name]
    return {e: [x for x in items if _band(x) in keep] for e, items in groups.items()}


def usable(groups, ea, eb, min_bands=2):
    """A stack is compared only when both epochs share >= min_bands detectors;
    one detector alone is a single exposure pair, noisier than the website's
    other comparisons."""
    a = {_band(x) for x in groups.get(ea, [])}
    b = {_band(x) for x in groups.get(eb, [])}
    return len(a & b) >= min_bands


def _pos(d):
    p = d.get("pos_plus") or d.get("pos") or d.get("pos_minus") or d.get("position")
    return None if p is None else (float(p[0]), float(p[1]))


def _lobes(d):
    return [tuple(map(float, d[k])) for k in ("pos_plus", "pos_minus", "pos", "position")
            if d.get(k) is not None]


def merge(primary, extra, radius_px=None, same_pair=True):
    """Extra-stack detections not already found by the all-detector stack.

    A detection is "already found" when any of its lobes lies within
    radius_px (default config.MERGE_RADIUS_PX) of a lobe of a primary
    detection -- from the same epoch pair (same_pair=True, one comparison) or
    from any pair (same_pair=False, the website's merged list).  Among the
    extras themselves the strongest is kept (red and blue often both see a
    change that spans the band).  Kept extras keep their ``stack``
    ("red"/"blue"); primaries get ``stack`` "all".
    """
    r = float(config.MERGE_RADIUS_PX if radius_px is None else radius_px)
    for d in primary:
        d.setdefault("stack", "all")
    key_of = (lambda d: tuple(d.get("epochs") or ())) if same_pair else (lambda d: ())
    taken = {}
    for d in primary:
        taken.setdefault(key_of(d), []).extend(_lobes(d))
    out = []
    for d in sorted(extra, key=lambda x: -abs(float(x.get("snr") or 0.0))):
        key = key_of(d)
        lobes = _lobes(d)
        near = taken.setdefault(key, [])
        if any(np.hypot(a[0] - b[0], a[1] - b[1]) <= r for a in lobes for b in near):
            continue
        out.append(d)
        near.extend(lobes)
    return out


def s_at(S, pos, half=1):
    """Signed S of largest magnitude within +-half px of pos (y, x); nan off-map."""
    if S is None or pos is None:
        return float("nan")
    y, x = int(round(pos[0])), int(round(pos[1]))
    ny, nx = S.shape
    if not (0 <= y < ny and 0 <= x < nx):
        return float("nan")
    box = S[max(0, y - half):y + half + 1, max(0, x - half):x + half + 1]
    box = box[np.isfinite(box)]
    if not box.size:
        return float("nan")
    return float(box[np.argmax(np.abs(box))])


def annotate(dets, smaps):
    """d["stack_s"] = {stack: S at the detection's main lobe} for each stack
    whose S map exists for the detection's epoch pair.

    smaps -- {(ea, eb): {stack_name: S}}.
    """
    for d in dets:
        maps = smaps.get(tuple(d.get("epochs") or ()), {})
        p = _pos(d)
        d["stack_s"] = {n: round(s_at(S, p), 3) for n, S in maps.items()}
    return dets
