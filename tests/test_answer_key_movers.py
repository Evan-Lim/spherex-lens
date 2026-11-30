"""Real movers in the answer key (audit P7, 2026-11-25)."""
import numpy as np

import config
from spherexlens.eval import answer_key, harness

RA, DEC = 150.0, 2.0
MJD_A, MJD_B = 58000.0, 58365.25          # one year


def _wcs():
    return harness.make_target_wcs(RA, DEC, npix=100)


def test_field_target_joins_the_key_as_a_mover():
    target = {"ra": RA, "dec": DEC, "pm_ra": 0.0, "pm_dec": 8000.0, "pos_epoch": 2017.7, "common": "Y dwarf"}
    key = answer_key.build_answer_key({}, MJD_A, MJD_B, _wcs(), 100, target=target)
    assert len(key) == 1 and key[0]["class"] == "high_pm_star" and key[0]["source"] == "target"
    assert key[0]["displacement_arcsec"] == 8.0


def test_target_also_in_gaia_is_not_counted_twice():
    target = {"ra": RA, "dec": DEC, "pm_ra": 0.0, "pm_dec": 8000.0, "pos_epoch": 2016.0}
    gaia = [{"ra": RA, "dec": DEC, "pm_ra": 0.0, "pm_de": 8000.0, "gmag": 11.0, "source_id": "g"}]
    key = answer_key.build_answer_key({"gaia": gaia}, MJD_A, MJD_B, _wcs(), 100, target=target)
    assert len([k for k in key if k["class"] == "high_pm_star"]) == 1


def test_slow_target_and_unmeasurable_mover_stay_out():
    slow = {"ra": RA, "dec": DEC, "pm_ra": 0.0, "pm_dec": 1000.0, "pos_epoch": 2016.0}
    assert answer_key.build_answer_key({}, MJD_A, MJD_B, _wcs(), 100, target=slow) == []
    fast = dict(slow, pm_dec=8000.0)
    blind = np.zeros((100, 100), bool)                     # everything around it masked (Barnard's Star)
    assert answer_key.build_answer_key({}, MJD_A, MJD_B, _wcs(), 100, valid=blind, target=fast) == []


def test_masked_core_with_a_usable_ring_still_counts():
    valid = np.ones((100, 100), bool)
    valid[47:54, 47:54] = False                           # saturated core masked, wings usable
    fast = {"ra": RA, "dec": DEC, "pm_ra": 0.0, "pm_dec": 3000.0, "pos_epoch": 2017.7}
    key = answer_key.build_answer_key({}, MJD_A, MJD_B, _wcs(), 100, valid=valid, target=fast)
    assert len(key) == 1


def test_two_arcsec_threshold():
    assert config.ANSWER_KEY_MIN_DISPLACEMENT_ARCSEC == 2.0
