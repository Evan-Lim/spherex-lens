"""Gate: per-field and definition-aware checks (audit P14, 2026-11-25)."""
from spherexlens.eval import gate

DEF = "signal the planted source produces in the difference map S (calibrated per field)"


def _m(rec=0.9, fields=None, snr_def=DEF, mode="website", cand=1.0):
    return {"injection": {"recall_overall": rec, "recall_findable": rec, "snr_definition": snr_def,
                          "by_category": {"mover": {"recall": rec}}},
            "null_test": {"false_alarms_per_field": 30.0, "candidate_false_alarms_per_field": cand, "mode": mode},
            "fields": fields or []}


def test_identical_passes():
    assert gate.compare(_m(), _m()) == []


def test_one_field_drop_is_caught_when_comparable():
    base = _m(fields=[{"target": "Q", "n_exposures": 24, "injection_recall_findable": 0.9}])
    new = _m(fields=[{"target": "Q", "n_exposures": 24, "injection_recall_findable": 0.6}])
    fails = gate.compare(new, base)
    assert any("field Q" in f for f in fails)


def test_field_with_changed_exposures_is_a_note_not_a_failure():
    base = _m(fields=[{"target": "Q", "n_exposures": 12, "injection_recall_findable": 0.9}])
    new = _m(fields=[{"target": "Q", "n_exposures": 24, "injection_recall_findable": 0.5}])
    notes = []
    assert gate.compare(new, base, notes=notes) == []
    assert any("12 -> 24 exposures" in n for n in notes)


def test_definition_change_is_a_note_not_a_failure():
    base = _m(rec=0.95, snr_def="matched-filter SNR against the measured image noise")
    new = _m(rec=0.70)
    notes = []
    assert gate.compare(new, base, notes=notes) == []
    assert any("definition changed" in n for n in notes)


def test_old_baseline_without_null_mode_counts_as_band_mode():
    base = _m(cand=1.0); base["null_test"].pop("mode")
    notes = []
    assert gate.compare(_m(cand=20.0), base, notes=notes) == []       # website-mode vs old band-mode
    assert any("null_test" in n for n in notes)
    assert gate.compare(_m(cand=20.0), _m(cand=1.0))                   # same mode: a real regression
