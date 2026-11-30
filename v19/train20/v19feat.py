"""Thin alias: the v19 features live in the repo (spherexlens/ml/v19feat.py) so training and the website compute
them with the same code."""
import sys
sys.path.insert(0, r"C:/Users/User/spherex-lens")
from spherexlens.ml.v19feat import *          # noqa: F401,F403
from spherexlens.ml.v19feat import NAMES, extra, lnlam   # noqa: F401
