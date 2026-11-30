# spherex-ml — SPHEREx-Lens machine-learning research

Training code, data and results behind the SPHEREx-Lens website's real/bogus model.
The website itself lives in a separate repo (`C:\Users\User\spherex-lens`); its current model is **v19**
(`rb-v19-2026.11.30`), built in `v19/train21`.

- **Code, docs and small results are in git.** Data (downloaded images, labels, catalogues, light curves) and
  trained model files are not; they are listed in [DATA.md](DATA.md) and kept on disk / Google Drive.
- Python environment: `.venv` (training). Labelling also uses the website repo's `.venv`.

## Layout

```
spherex-ml/
├── README.md, DATA.md
├── v1/ ... v15/     one folder per early model: README (what it did, results) + copies of its scripts
├── v16/             repo_v16 (website code at v16), sandbox_v16 (ML sandbox for v2-v16, original patch images)
├── v17/             v17 code + track2 (catalogues), track3 (asteroid exam), v16 data audit
├── v18/             v18 code + track4 (42 original patches), track5 (asteroid/glitch build), track6 (OGLE), report v1-v18
└── v19/             the current model
    ├── train21/     v19 pipeline: field choice, download, labels, ATLAS, training, export   (see its README)
    │   └── experiments/   one-off checks and abandoned ideas
    ├── train20/     v19 helper library
    ├── reports/     audits 20-22 and reports
    └── archive/     superseded v19 material
```

v19 still reads from v16-v18 (patch images, catalogues, OGLE, old patches): the scripts point at these folders, and image paths
stored in old data files (written before this layout) are translated to the new folders when they are read.

## History in one line per model

v1 (Nov 13) synthetic labels → v16/v17 data-centric rebuild → v18 (Nov 25, 281 real changes, mostly LMC) →
**v19 (Nov 30): 1,296 real SPHEREx fields through the website path, ATLAS-checked labels, no simulated data**.
Report: `spherex-lens/docs/ml-report-v19.html`; model card: `spherex-lens/ml/MODEL_CARD.md`.
