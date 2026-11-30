"""The model's opinion next to the catalogue sorting (audit P2 shadow/filter, P12 artefacts)."""
from spherexlens.ml import serve


def dets():
    return [{"category": "CANDIDATE", "ml": {"real_bogus": 0.9}},
            {"category": "KNOWN_STATIC_CHANGED", "ml": {"real_bogus": 0.1}},
            {"category": "BRIGHT_STAR_ARTEFACT", "ml": {"real_bogus": 0.95}},
            {"category": "BRIGHT_STAR_ARTEFACT", "ml": {"real_bogus": 0.3}},
            {"category": "KNOWN_VARIABLE", "ml": {"real_bogus": 0.2}},
            {"category": "CANDIDATE"}]                                   # unscored: left alone


def test_shadow_mode_adds_opinions_and_moves_nothing():
    d = dets()
    c = serve.model_check(d, mode="shadow")
    assert [x.get("ml", {}).get("check") for x in d] == ["agrees", "disagrees", "may_be_real", None, None, None]
    assert not any((x.get("ml") or {}).get("shown_as") for x in d)
    assert c == {"mode": "shadow", "agrees": 1, "disagrees": 1, "may_be_real": 1, "low_confidence": 0}


def test_filter_mode_moves_rejected_candidates_to_low_confidence():
    d = dets()
    c = serve.model_check(d, mode="filter")
    assert d[1]["ml"]["shown_as"] == "low_confidence"
    assert "shown_as" not in d[0]["ml"] and "shown_as" not in d[2]["ml"]
    assert c["low_confidence"] == 1


def test_off_mode_does_nothing():
    d = dets()
    serve.model_check(d, mode="off")
    assert not any("check" in (x.get("ml") or {}) for x in d)


def test_default_mode_is_shadow():
    import config
    assert config.ML_SORTING_MODE == "shadow"


def _ranked(ps):
    return [{"category": "KNOWN_STATIC_CHANGED", "snr": 50 - i, "ml": {"real_bogus": p}} for i, p in enumerate(ps)]


def test_display_cap_shadow_adds_only_model_picks_beyond_the_strongest():
    d = _ranked([0.1, 0.2, 0.9, 0.05, 0.8])                  # the strongest 2 shown, then picks
    kept = serve.display_cap(d, mode="shadow", n_show=2)
    assert [x["ml"]["real_bogus"] for x in kept] == [0.1, 0.2, 0.9, 0.8]
    assert [x["ml"].get("model_pick", False) for x in kept] == [False, False, True, True]


def test_display_cap_off_and_filter():
    d = _ranked([0.1, 0.2, 0.9])
    assert len(serve.display_cap(d, mode="off", n_show=2)) == 2
    assert len(serve.display_cap(d, mode="filter", n_show=2)) == 3
