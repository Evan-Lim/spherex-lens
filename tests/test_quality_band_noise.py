"""Exposure noise is judged against the same detector's exposures (config.EQ_NOISE_REFERENCE="band").

Crowded fields (Galactic bulge, Proxima Cen, SgrA*) have neighbour-pixel scatter 14-20x the VARIANCE
prediction because stars do not cancel in the differences; the old absolute reference dropped whole
detectors there.  The same detector sees the same stars in every exposure, so crowding cancels.
"""
import config
from spherexlens.imaging import score_exposures


def _e(epoch, band, nr, flag=0.02):
    return {"epoch": epoch, "band": band, "obs_id": f"{epoch}{band}{nr}", "psf_fwhm_arcsec": 9.9,
            "metrics": {"flag_frac": flag, "noise_ratio": nr}}


def _crowded():
    # D1-D4 crowded (noise 14-20x expected), D5-D6 less so; two exposures per detector and epoch
    E = []
    for ep in (0, 1):
        for b, nr in (("D1", 14.5), ("D2", 19.0), ("D3", 20.0), ("D4", 14.0), ("D5", 5.5), ("D6", 3.6)):
            E += [_e(ep, f"SPHEREx-{b}", nr), _e(ep, f"SPHEREx-{b}", nr * 1.03)]
    return E


def test_crowded_field_keeps_every_detector(monkeypatch):
    monkeypatch.setattr(config, "EQ_NOISE_REFERENCE", "band")
    E = score_exposures(_crowded())
    assert all(e["kept"] for e in E)


def test_old_rule_dropped_crowded_detectors(monkeypatch):
    monkeypatch.setattr(config, "EQ_NOISE_REFERENCE", "epoch")
    E = score_exposures(_crowded())
    kept = {e["band"] for e in E if e["kept"]}
    assert kept == {"SPHEREx-D5", "SPHEREx-D6"}


def test_genuinely_bad_exposure_still_dropped(monkeypatch):
    monkeypatch.setattr(config, "EQ_NOISE_REFERENCE", "band")
    E = _crowded()
    bad = _e(1, "SPHEREx-D2", 19.0 * 3.5)          # 3.5x its own detector's siblings
    E.append(bad)
    score_exposures(E)
    assert not bad["kept"]
    assert any("same-detector median" in r for r in bad["reasons"])


def test_default_is_band_reference():
    assert config.EQ_NOISE_REFERENCE == "band"
