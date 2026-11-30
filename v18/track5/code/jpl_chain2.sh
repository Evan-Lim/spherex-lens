#!/bin/bash
# one JPL consumer at a time (JPL answers HTTP 429 above 2 concurrent requests)
PY=/c/Users/User/spherex-ml/.venv/Scripts/python.exe
cd /c/Users/User/spherex-ml/v18/track5/code
alive() { powershell -NoProfile -Command "if (Get-CimInstance Win32_Process -Filter \"Name='python.exe'\" | Where-Object { \$_.CommandLine -like '*$1*' }) { exit 0 } else { exit 1 }"; }
while alive partner_jpl2; do sleep 30; done
echo "$(date) partner old done" >> ../logs/jpl_chain.log
while true; do
  if alive select5; then sel=1; else sel=0; fi
  JPL_CONC=2 $PY partner_jpl2.py "C:/Users/User/spherex-ml/v18/track5/specs/*.json" >> ../logs/partner_new.out 2>&1
  echo "$(date) partner new pass (select running=$sel)" >> ../logs/jpl_chain.log
  [ $sel = 0 ] && break
  sleep 60
done
JPL_CONC=2 $PY glitch_real7.py > ../logs/glitch_real7.out 2>&1
echo "$(date) realexam7 done" >> ../logs/jpl_chain.log
