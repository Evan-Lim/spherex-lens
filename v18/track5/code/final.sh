#!/bin/bash
# final assembly after all JPL work: labels -> v17 scores -> summary
PY=/c/Users/User/spherex-ml/.venv/Scripts/python.exe
cd /c/Users/User/spherex-ml/v18/track5/code
WORKERS=3 $PY label5.py all > ../logs/label_all.out 2>&1
$PY score5.py > ../logs/score5.out 2>&1
$PY summarize5.py > ../logs/summarize5.out 2>&1
$PY write_summary5.py > ../logs/write_summary5.out 2>&1
echo "$(date) final done" >> ../logs/jpl_chain.log
