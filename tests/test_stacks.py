"""Red / blue detector stacks (spherexlens/stacks.py, audit P18)."""
import numpy as np

import config
from spherexlens import stacks


def test_extra_stacks_parses_setting():
    assert stacks.extra_stacks("all") == ()
    assert stacks.extra_stacks("all,red,blue") == ("blue", "red")
    assert stacks.extra_stacks(" Red ") == ("red",)
    assert stacks.extra_stacks(["all", "blue"]) == ("blue",)


def test_default_searches_blue_and_red_stacks():
    # on since v19, which was trained on the red/blue detections (its stack inputs need them)
    assert set(stacks.extra_stacks(config.DETECTION_STACKS)) == {"blue", "red"}


def test_subset_keeps_the_stack_detectors_for_both_exposure_flavours():
    g = {0: [("a1", "SPHEREx-D1"), ("a5", "SPHEREx-D5")],
         1: [{"path": "b2", "band": "SPHEREx-D2"}, {"path": "b6", "band": "SPHEREx-D6"}]}
    blue = stacks.subset(g, "blue")
    red = stacks.subset(g, "red")
    assert blue[0] == [("a1", "SPHEREx-D1")] and blue[1][0]["path"] == "b2"
    assert red[0] == [("a5", "SPHEREx-D5")] and red[1][0]["path"] == "b6"
    assert stacks.subset(g, "all") is g


def test_usable_needs_two_shared_detectors():
    g = {0: [("x", "SPHEREx-D4"), ("y", "SPHEREx-D5")], 1: [("z", "SPHEREx-D4")]}
    assert not stacks.usable(g, 0, 1)
    g[1].append(("w", "SPHEREx-D5"))
    assert stacks.usable(g, 0, 1)


def _det(y, x, snr, epochs=(0, 1), **kw):
    return dict(kind="monopole", pos=(y, x), snr=snr, epochs=epochs, **kw)


def test_merge_drops_extras_already_found_and_keeps_strongest_extra():
    primary = [_det(50, 50, 9.0)]
    extra = [_det(51, 50, 12.0, stack="red"),          # same object as the primary -> dropped
             _det(20, 20, 7.0, stack="blue"),
             _det(20, 21, 8.0, stack="red"),            # red and blue see one change -> one kept
             _det(90, 90, 6.5, stack="red", epochs=(1, 2))]
    out = stacks.merge(primary, extra)
    assert primary[0]["stack"] == "all"
    assert [(d["pos"], d["stack"]) for d in out] == [((20, 21), "red"), ((90, 90), "red")]


def test_merge_same_pair_flag():
    primary = [_det(50, 50, 9.0, epochs=(0, 1))]
    extra = [_det(50, 50, 7.0, epochs=(1, 2), stack="red")]
    assert len(stacks.merge(primary, extra, same_pair=True)) == 1
    assert stacks.merge(primary, extra, same_pair=False) == []


def test_annotate_reads_signed_peak_in_each_stack():
    S_all = np.zeros((10, 10)); S_red = np.zeros((10, 10)); S_red[5, 6] = -8.0
    d = _det(5, 5, 7.0)
    stacks.annotate([d], {(0, 1): {"all": S_all, "red": S_red}})
    assert d["stack_s"] == {"all": 0.0, "red": -8.0}
    assert np.isnan(stacks.s_at(S_all, (40, 40)))


def test_model_stack_inputs():
    from spherexlens.ml import v19
    d1 = {"stack": "red", "stack_s": {"all": 2.0, "blue": -1.0, "red": 7.0}}
    d2 = {"stack_s": {"all": 6.5}}
    X = v19.stack_vectors([d1, d2])
    assert X.shape == (2, len(v19.STACK_NAMES))
    assert list(X[0]) == [2.0, -1.0, 7.0, 0.0, 1.0, 1.0]
    assert X[1][0] == 6.5 and np.isnan(X[1][1]) and np.isnan(X[1][5]) and X[1][3] == 0.0
