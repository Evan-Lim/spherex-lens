# v1 — the production baseline (rb-2026.11.13-1)

One gradient-boosted tree model (HistGradientBoosting) on 22 numbers per detection, with isotonic calibration. Data: 12,150 labelled detections from 18 patches; 6,519 'real' were almost all injected synthetic sources, 5,631 'bogus' were half-split null tests and masked pixels. Held-out precision 0.957, recall 0.930.

**What we learned:** The score was inflated: movers were all dipoles and almost no bogus examples were, so 'is it a dipole?' alone looked like perfect skill; the 'mask' label was defined by a feature (masked_frac); 6 of the 22 features were always empty.

## Files here (copies for reference)

| file | what | original (still runs from there) |
|---|---|---|
| `code/real_bogus-rb-2026.11.13-1.json` | model card | `spherex-lens/ml/models/real_bogus-rb-2026.11.13-1.json` |
| `code/train.py` | training code | `spherex-lens/spherexlens/ml/train.py` |

**Where the rest is:** trained inside the website repo (spherex-lens: spherexlens/ml/train.py); the model file is spherex-lens/ml/models/real_bogus-rb-2026.11.13-1.joblib.

Full story of v1-v18: `v18/report_v1-v18/ml-report-v1-v18.html`.
