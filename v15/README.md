# v15 — two pipeline bugs found

Bug 1: the pipeline compared each star at different wavelengths in the two epochs, so a star's colour looked like a brightness change (4-16% per detector). Bug 2: SPHEREx flags a moving asteroid's pixels as 'outlier' and the co-add masked them (asteroids found in 14 of 40 fields; 64 of 67 after the fix).

**What we learned:** Both bugs fixed for v16.

## Files here (copies for reference)

| file | what | original (still runs from there) |
|---|---|---|
| `code/v15.py` | training script | `v16/sandbox_v16/mlsandbox/v15.py` |
| `code/probe15.py` | probe | `v16/sandbox_v16/mlsandbox/probe15.py` |
| `code/sweep15.py` | sweep | `v16/sandbox_v16/mlsandbox/sweep15.py` |

Full story of v1-v18: `v18/report_v1-v18/ml-report-v1-v18.html`.
