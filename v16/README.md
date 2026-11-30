# v16 — the last algorithm-era model

Both pipeline bugs found in v15 were fixed (matched-wavelength images; asteroid pixels no longer masked).
Results (answer key v6): 23% of real variables (15/65), 3.0% glitches passed, 1.9% steady false alarms, calibration error 6.2%,
real asteroids 58/65. Built into the website code as an optional model, off by default.

| folder | what |
|---|---|
| `sandbox_v16/mlsandbox/` | the ML sandbox used for v2-v16: code (`v3.py`...`v15.py`, `physics*.py`, `export_v16.py`), datasets, models, and the original patch images (`fullcache/`, still used by v19) |
| `sandbox_v16/` (other folders) | pipeline evaluations, website snapshots, live cache, docs |
| `repo_v16/` | the website code as it was at v16 (still used by v17-v19 scripts) |
