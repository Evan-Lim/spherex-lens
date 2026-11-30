"""
Metrics regression gate (Phase 4.6; per-field and definition checks added 2026-11-25, audit P14).

    python -m spherexlens.eval.gate [--metrics eval/metrics.json]
                                    [--baseline eval/baseline_metrics.json]

Fails (exit 1) when precision, recall or PR-AUC fall more than TOLERANCE below
the committed baseline, or a false-alarm rate rises more than TOLERANCE above
it.  Also checks planted-source recall per category and per field, because one
field once moved the overall number by itself.  Two situations are notes, not
failures:
  * a metric whose DEFINITION changed (S/N definition of planted sources, mode of
    the empty-sky test) -- old and new numbers measure different things, so the
    baseline must be renewed instead;
  * a field whose number of exposures changed -- its numbers are not comparable.
Exits 0 with a note when either file is missing, so a clone without real data
still passes CI.
"""
import argparse
import json
import math
import os
import sys

TOLERANCE = 0.02
FIELD_TOLERANCE = 0.08          # per-field planted recall: ~700 sources per field, SE ~ 0.02

# (json path, higher_is_better, definition path or None)
CHECKS = (
    # the classifier numbers are only comparable on the same test set (v1: 4 held-out fields; v19: 245 locked fields)
    (("classifier", "precision"), True, ("classifier", "split")),
    (("classifier", "recall"), True, ("classifier", "split")),
    (("classifier", "pr_auc"), True, ("classifier", "split")),
    (("injection", "recall_overall"), True, ("injection", "snr_definition")),
    (("injection", "recall_findable"), True, ("injection", "snr_definition")),
    (("injection", "by_category", "mover", "recall"), True, ("injection", "snr_definition")),
    (("injection", "by_category", "brightening", "recall"), True, ("injection", "snr_definition")),
    (("injection", "by_category", "fading", "recall"), True, ("injection", "snr_definition")),
    (("null_test", "false_alarms_per_field"), False, ("null_test", "mode")),
    (("null_test", "candidate_false_alarms_per_field"), False, ("null_test", "mode")),
)


def _get(d, path):
    """A finite, non-boolean number at ``path``, else None."""
    for key in path:
        if not isinstance(d, dict) or key not in d:
            return None
        d = d[key]
    if isinstance(d, bool) or not isinstance(d, (int, float)) or not math.isfinite(d):
        return None
    return d


def _raw(d, path):
    for key in path:
        if not isinstance(d, dict) or key not in d:
            return None
        d = d[key]
    return d


def _definition(d, path):
    """The recorded definition at ``path``; a missing null-test mode means the old 'band' test."""
    v = _raw(d, path)
    if v is None and path == ("null_test", "mode"):
        return "band"
    return v


def compare(metrics, baseline, tolerance=TOLERANCE, notes=None):
    """List of regression descriptions.  ``notes`` (a list) collects non-failures."""
    failures = []
    notes = [] if notes is None else notes
    for path, higher, dpath in CHECKS:
        new, old = _get(metrics, path), _get(baseline, path)
        if old is None:
            continue                    # not baselined yet: nothing to protect
        if dpath and _definition(metrics, dpath) != _definition(baseline, dpath):
            notes.append(f"{'.'.join(path)}: definition changed ({'.'.join(dpath)}) -- "
                         "not compared; renew the baseline")
            continue
        if new is None:
            # a baselined metric that vanished, became null/NaN or a bool is a
            # regression, not a pass
            failures.append(f"{'.'.join(path)}: {old:.3f} -> missing/non-finite")
            continue
        worse = (old - new) if higher else (new - old)
        if worse > tolerance:
            failures.append(f"{'.'.join(path)}: {old:.3f} -> {new:.3f}")
    failures += compare_fields(metrics, baseline, notes)
    return failures


def compare_fields(metrics, baseline, notes):
    """Per-field planted-source recall, only for fields with the same exposures and definition."""
    if _raw(metrics, ("injection", "snr_definition")) != _raw(baseline, ("injection", "snr_definition")):
        return []
    old = {f.get("target"): f for f in baseline.get("fields") or [] if isinstance(f, dict)}
    out = []
    for f in metrics.get("fields") or []:
        b = old.get(f.get("target"))
        if not b:
            continue
        if f.get("n_exposures") != b.get("n_exposures"):
            notes.append(f"field {f.get('target')}: {b.get('n_exposures')} -> {f.get('n_exposures')} "
                         "exposures -- not compared")
            continue
        key = "injection_recall_findable" if _get(b, ("injection_recall_findable",)) is not None else "injection_recall"
        n, o = _get(f, (key,)), _get(b, (key,))
        if n is not None and o is not None and o - n > FIELD_TOLERANCE:
            out.append(f"field {f.get('target')} {key}: {o:.3f} -> {n:.3f}")
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--metrics", default="eval/metrics.json")
    ap.add_argument("--baseline", default="eval/baseline_metrics.json")
    args = ap.parse_args(argv)
    if not (os.path.exists(args.metrics) and os.path.exists(args.baseline)):
        print("metrics gate: no metrics/baseline yet -- skipped")
        return 0
    with open(args.metrics) as f:
        metrics = json.load(f)
    with open(args.baseline) as f:
        baseline = json.load(f)
    notes = []
    failures = compare(metrics, baseline, notes=notes)
    for line in notes:
        print("NOTE", line)
    for line in failures:
        print("REGRESSION", line)
    print("metrics gate:", "FAIL" if failures else "ok")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
