"""Known variables split by whether they really changed between the visits (audit P8)."""
import importlib.util
import os

import numpy as np

from spherexlens.eval import answer_key, harness

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("akc", os.path.join(HERE, "..", "scripts", "answer_key_changes.py"))
akc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(akc)

STAR = {"field": "F", "name": "V1 Ori", "ra": 10.0, "dec": 0.0, "mag": 13.0, "mjd_a": 60000.0, "mjd_b": 60200.0,
        "catalogs": {"gaia": [{"ra": 10.0, "dec": 0.0, "gmag": 13.0, "rpmag": 12.5}]}}
HEAD = "###MJD m dm uJy duJy F err chi/N RA Dec x y maj min phi apfit mag5sig Sky Obs\n"


def lc(delta_ujy, n=6, noise=5.0, seed=0):
    rng = np.random.default_rng(seed)
    lines = []
    for t0, base in ((60000.0, 0.0), (60200.0, delta_ujy)):
        for i in range(n):
            f = base + rng.normal(0, noise)
            lines.append(f"{t0 + 0.5 * i:.5f} 17.0 0.05 {f:.1f} {noise:.1f} o 0 1.0 10 0 1 1 2 2 0 0 19 21 x")
    return HEAD + "\n".join(lines) + "\n"


def test_a_clear_brightening_is_changed():
    F0 = 10 ** (-0.4 * (12.5 - 23.9))                     # RP 12.5 -> about 36,300 uJy
    lab, why, bands = akc.label(STAR, lc(+0.2 * F0))          # ~0.2 mag brighter
    assert lab == "changed" and bands["o"]["dm"] < -0.1


def test_no_change_is_steady():
    lab, _, _ = akc.label(STAR, lc(0.0))
    assert lab == "steady"


def test_saturated_or_missing_data_is_unknown():
    bright = dict(STAR, catalogs={"gaia": [{"ra": 10.0, "dec": 0.0, "gmag": 9.0, "rpmag": 8.5}]})
    assert akc.label(bright, lc(0.0))[0] == "unknown"
    assert akc.label(STAR, HEAD)[0] == "unknown"


def test_summary_splits_variables_by_change():
    key = [{"class": "vsx_variable", "change": "changed", "detected": True},
           {"class": "vsx_variable", "change": "changed", "detected": False},
           {"class": "vsx_variable", "change": "steady", "detected": False},
           {"class": "vsx_variable", "change": "unknown", "detected": False}]
    s = answer_key.summarise([key], n_boot=10)
    assert s["recall_changed"] == 0.5
    assert s["vsx_by_change"]["steady"] == {"n": 1, "n_detected": 0, "recall": 0.0}
    assert s["recall"] == 0.25                              # the old lower bound is still reported


def test_labels_only_apply_to_the_visits_they_were_measured_for():
    labels = {("F", "V1 Ori"): {"label": "changed", "mjd_a": 60000.0, "mjd_b": 60200.0}}
    assert answer_key._change_label("F", "V1 Ori", 60003.0, 60198.0, labels) == "changed"
    assert answer_key._change_label("F", "V1 Ori", 60100.0, 60200.0, labels) == "unknown"
    assert answer_key._change_label("G", "V1 Ori", 60000.0, 60200.0, labels) == "unknown"
