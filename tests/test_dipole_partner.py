"""A mover whose fainter lobe misses the cut can still pair (audit P9, config.DIPOLE_PARTNER_SIGMA)."""
import numpy as np

from step3_zogy import find_detections


def blob(S, y, x, a, s=1.4):
    yy, xx = np.mgrid[0:S.shape[0], 0:S.shape[1]]
    S += a * np.exp(-((xx - x) ** 2 + (yy - y) ** 2) / (2 * s * s))


def kinds(dets):
    return sorted(d["kind"] for d in dets)


def test_weak_minus_lobe_pairs_only_when_enabled():
    S = np.zeros((60, 60)); blob(S, 30, 30, 8.0); blob(S, 30, 35, -4.5)
    assert kinds(find_detections(S, 3.0, 1.0, sigma_thresh=6.0, partner_sigma=6.0)) == ["monopole"]
    d = find_detections(S, 3.0, 1.0, sigma_thresh=6.0, partner_sigma=3.0)
    assert kinds(d) == ["dipole"] and d[0]["weak_lobe"] == "minus" and d[0]["snr"] > 6


def test_weak_plus_lobe_pairs_with_a_strong_trough():
    S = np.zeros((60, 60)); blob(S, 30, 30, -8.0); blob(S, 30, 35, 4.5)
    assert kinds(find_detections(S, 3.0, 1.0, sigma_thresh=6.0, partner_sigma=6.0)) == ["monopole_negative"]
    d = find_detections(S, 3.0, 1.0, sigma_thresh=6.0, partner_sigma=3.0)
    assert kinds(d) == ["dipole"] and d[0]["weak_lobe"] == "plus"
    assert d[0]["snr"] > 6                                 # significance of the strong lobe


def test_amplitude_ratio_still_blocks_unrelated_pairs():
    S = np.zeros((60, 60)); blob(S, 30, 30, 10.0); blob(S, 30, 35, -4.0)   # ratio 2.5 > 2
    assert kinds(find_detections(S, 3.0, 1.0, sigma_thresh=6.0, partner_sigma=3.0)) == ["monopole"]


def test_weak_blobs_alone_are_never_detections():
    S = np.zeros((60, 60)); blob(S, 20, 20, 4.5); blob(S, 40, 40, -4.5)
    assert find_detections(S, 3.0, 1.0, sigma_thresh=6.0, partner_sigma=3.0) == []


def test_strong_pairs_unchanged_by_the_option():
    S = np.zeros((60, 60)); blob(S, 30, 30, 9.0); blob(S, 30, 35, -8.0); blob(S, 10, 10, 7.0)
    a = find_detections(S, 3.0, 1.0, sigma_thresh=6.0, partner_sigma=6.0)
    b = find_detections(S, 3.0, 1.0, sigma_thresh=6.0, partner_sigma=3.0)
    assert [(x["kind"], x.get("pos_plus") or x.get("pos")) for x in a] == \
           [(x["kind"], x.get("pos_plus") or x.get("pos")) for x in b]


def test_on_by_default():
    import config
    assert config.DIPOLE_PARTNER_SIGMA == 3.0
    S = np.zeros((60, 60)); blob(S, 30, 30, 8.0); blob(S, 30, 35, -4.5)
    assert kinds(find_detections(S, 3.0, 1.0, sigma_thresh=6.0)) == ["dipole"]
