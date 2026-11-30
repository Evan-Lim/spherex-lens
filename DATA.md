# Data (not in git)

Everything below is kept on disk and backed up to Google Drive, unchanged. Git holds only code, docs and small
results; `.gitignore` keeps these folders out. To restore, copy each folder back to the same path.

## v19 (the current model) — `v19/train21/`

| folder | what | size |
|---|---|---|
| `cache/` | downloaded SPHEREx DR1 + QR3 cut-outs, 1,296 fields (raw training data) | ~26 GB |
| `out/` | website-path detections with labels, null tests (`a21_*`, `c2*_null_*`, `extra_uncat.json`) | ~1.3 GB |
| `snap27/` | frozen snapshot v19 (cand27) was trained on — needed to reproduce v19 | ~1.3 GB |
| `snap26/` | frozen snapshot of cand26 | ~1 GB |
| `atlas22/` | ATLAS forced-photometry light curves (`raw/`), verdicts, check stars | ~150 MB |
| `catalogs/`, `catalogs_bad/` | label catalogues per field; incomplete ones set aside | |
| `realexam21/`, `startables21/` | per-field label tables (`.npz`) | |
| `results/` | candidate scores (`.npy`) and models `cand25f/26/27_model.joblib` (`.json` results are in git) | ~26 MB |
| `selcache/`, `sia/`, `data_cache/` | field-selection catalogues, archive query results | |
| `logs/`, `claims/` | run logs and queue locks (not needed to reproduce) | |

## Older building blocks v19 still uses

| folder | what |
|---|---|
| `v18/track4/` (cache, realexam8, startables, ogle, sia, dl) | the 42 original patches: images, label tables, OGLE lists (~1.2 GB) |
| `v17/track2/` (catalogs, data_cache) | catalogues of the 42 original patches |
| `v18/track6/ogle/` | OGLE variable-star catalogue |
| `v16/sandbox_v16/mlsandbox/` | original patch images (`fullcache`) and the old ML sandbox |
| `v17/track3/` | asteroid exam data |
| `v19/train20/` (out*, atlas, movers, a4_part_*) | v19 helper runs |

## Older data

`v18/track5/` (v18 asteroid / glitch / simulation build, ~12 GB), `v19/archive/cache_meta_*` (meta backups).

## Trained models

| file | where |
|---|---|
| v19 as served by the website | `spherex-lens/ml/models/real_bogus-rb-v19-2026.11.30.joblib` (in the website repo) |
| v19 training bundle | `v19/train21/results/cand27_model.joblib` |
| v18 | `spherex-lens/ml/models/real_bogus-rb-v18-2026.11.25.joblib` |

## Google Drive

Upload the whole `spherex-ml` folder (or zip each folder above first: many small files upload faster as one zip).
Restoring = copying back to `C:\Users\User\spherex-ml\` with the same folder names; scripts use these exact paths.
