# v19 training (`v19/train21`)

Everything that built the website's v19 model `rb-v19-2026.11.30` (= candidate `cand27`).
Python: `C:\Users\User\spherex-ml\.venv` (training) and the website repo's `C:\Users\User\spherex-lens\.venv`
(labelling runs the website's own pipeline code, so the model learns exactly what the website computes).

## Pipeline, in order

| step | script | venv | what it does | writes |
|---|---|---|---|---|
| 1 | `select22.py`, `select_gc.py`, `select23.py` | ML | choose sky fields (600 + 10 + 624) and lock 20% of each kind as the test set | `fields21.json`, `test22.json`, `test23.json` |
| 2 | `dl21.py` | ML | download SPHEREx DR1 + QR3 cut-outs from NASA's copy on AWS S3 | `cache/<field>/` |
| 3 | `cat21.py` (via `run21.py`) | ML | label catalogues (Gaia, WISE, VSX, ASAS-SN, Gaia classes, OGLE) | `catalogs/<field>.json` |
| 4 | `build21.py` (via `run21.py`) | ML | Track-4 labels: which stars changed, which stayed steady | `realexam21/`, `startables21/` |
| 5 | `a21_website.py` (via `run21.py`) | repo | run every field through the website path (all / blue / red stacks), attach labels | `out/a21_<field>.json` |
| 6 | `catfix22.py` | ML | re-fetch fields whose catalogues came back incomplete (internet outages) | |
| 7 | `c21_null.py`, `c22_null.py` | repo | split-visit null tests on real images = false alarms | `out/c2*_null_<field>.json` |
| 8 | `extra_uncat.py` | ML | uncatalogued changes | `out/extra_uncat.json` |
| 9 | `atlas22.py`, `atlas_verdict.py` | ML | ATLAS forced photometry for every changed / steady-check star; verdicts | `atlas22/` |
| 10 | `train22.py` (uses `train21.py`) | ML | train; `--final` = one evaluation on the locked fields; `--save` = model | `results/<tag>*` |
| 11 | `final15.py`, `timesplit22.py`, `accuracy27.py` | ML | the 15 targets, the time split, the website accuracy numbers | `results/` |
| 12 | `export27.py` | ML | export to the website's NumPy format + exact parity check | `spherex-lens/ml/models/` |

`queue22.py` runs steps 2-8 as a self-resuming background queue (`queue22.py run | ensure | status | stop`).

## How v19 was trained (reproduce)

```powershell
cd C:\Users\User\spherex-ml\v19\train21
$env:T22_OUT="snap27/out"; $env:T22_VERDICTS="snap27/verdicts.json"; $env:BALANCE="1"
..\..\.venv\Scripts\python.exe train22.py --tag cand27 --final --save
..\..\.venv\Scripts\python.exe export27.py
```
`snap27/` is the frozen data snapshot v19 was trained on (labels + ATLAS verdicts at 30 Nov 2026 09:27).

## Folders

| folder | what | in git |
|---|---|---|
| `cache/` | downloaded cut-outs, 1,296 fields (the raw data) | no (Google Drive) |
| `catalogs/`, `catalogs_bad/` | label catalogues; incomplete ones kept aside | `catalogs/` no, see DATA.md |
| `realexam21/`, `startables21/` | per-field label tables | no |
| `out/` | website-path detections with labels, null tests, uncatalogued changes | no |
| `snap26/`, `snap27/` | frozen snapshots cand26 / cand27 (v19) were trained on | no |
| `atlas22/` | ATLAS light curves and verdicts | no |
| `results/` | candidates: scores, `.json` results; `cand25f/26/27_model.joblib` | `.json` yes, models no |
| `selcache/`, `sia/`, `data_cache/`, `logs/`, `claims/` | selection catalogues, archive queries, logs, queue locks | no |
| `experiments/` | one-off checks and abandoned ideas (planted changes, look-alike tests, fairness checks, Azure sync) | yes |

Run experiments from this folder, e.g. `python experiments/check3.py` (several read `results/...` relative to here).

## Candidates (`results/`)

| tag | what |
|---|---|
| cand21 / cand22 / cand22nc / cand22u | first 10x-data practice rounds |
| cand24 / cand24nb / cand25 / cand26w3 | real-data-only practice runs (with / without shortcut fix, extra weight) |
| cand25f | first final test |
| cand26 | snapshot `snap26`, scored on test22 only |
| **cand27 = v19** | snapshot `snap27`, final test on all 245 locked fields |

Depends on (same `spherex-ml` folder, do not move): `../train20` (training library `train_v19.py`, website path `a4_website_path.py`),
`../../v17/track2` (catalogues), `../../v18/track4` (old patches, s3cut), `../../v18/track6` (OGLE), `../../v17`, `../../v16/repo_v16`, `../../v16/sandbox_v16`.
