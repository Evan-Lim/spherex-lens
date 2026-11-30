# v2 — four approaches compared

Trees tuned with Optuna, a CNN on the 4-layer image stamp, a hybrid, and ensembles/stacking. A leak test checked whether the models still work on examples made a different way.

**What we learned:** The models leaned on how each example was made. No saved score table survives; v2 picked the direction: trees plus a CNN.

## Files here (copies for reference)

| file | what | original (still runs from there) |
|---|---|---|
| `code/exp_tabular.py` | experiment | `v16/sandbox_v16/mlsandbox/exp_tabular.py` |
| `code/exp_cnn.py` | experiment | `v16/sandbox_v16/mlsandbox/exp_cnn.py` |
| `code/exp_ensemble.py` | experiment | `v16/sandbox_v16/mlsandbox/exp_ensemble.py` |
| `code/exp_leak.py` | experiment | `v16/sandbox_v16/mlsandbox/exp_leak.py` |

Full story of v1-v18: `v18/report_v1-v18/ml-report-v1-v18.html`.
