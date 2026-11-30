# spherex-ml — backup of the important parts (30 Nov 2026)

A copy of `C:\Users\User\spherex-ml` with everything needed to understand and reproduce v19, and nothing that can simply be
downloaded again. The full folder stays on the PC.

## What is in here

- All code, docs and small results of v1-v19 (README.md, DATA.md, every version folder).
- v19 data in `v19/train21/`:
  - `snap27/` — the exact data v19 was trained on (labelled detections, fake tests, ATLAS verdicts)
  - `atlas22/` — ATLAS light curves and verdicts
  - `results/` — every candidate's scores; models `cand25f/26/27_model.joblib` (cand27 = v19)
  - `catalogs/` — star catalogues per field, as fetched (archives change over time, so keep these for an exact re-run)
  - `realexam21/`, `startables21/` — per-field label tables
  - `selcache/` — field-selection catalogues

## What is NOT in here (and how to get it back)

| left out | size | how to get it back |
|---|---|---|
| `v19/train21/cache/` (SPHEREx images, 1,296 fields) | 26 GB | public NASA data: `python v19/train21/dl21.py` downloads it again |
| `v19/train21/out/` | 1.3 GB | same files as `snap27/out` plus abandoned planted-change runs |
| `v18/track5/` simulation data, `v17/track3/` asteroid exam data | ~14 GB | rebuildable from their scripts; not used by v19 |
| `v16/sandbox_v16/mlsandbox/fullcache`, `v18/track4/cache` (old patch images) | a few GB | public NASA data (track4 download scripts) |
| `.venv` | | `pip install` again |

## Restore

Copy the folders back into `C:\Users\User\spherex-ml\` at the same paths (the scripts use these exact paths), then re-download the
images if a re-run needs them. To reproduce v19's training: see `v19/train21/README.md`.
