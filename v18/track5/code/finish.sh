#!/bin/bash
PY=/c/Users/User/spherex-ml/.venv/Scripts/python.exe
cd /c/Users/User/spherex-ml/v18/track5/code
until grep -q "realexam7 done" ../logs/jpl_chain.log; do sleep 60; done
JPL_CONC=2 $PY partner_jpl2.py "C:/Users/User/spherex-ml/v17/track3/specs2/*.json" "C:/Users/User/spherex-ml/v18/track5/specs/*.json" > ../logs/partner_leftover.out 2>&1
echo "$(date) leftover partner done" >> ../logs/jpl_chain.log
bash final.sh
