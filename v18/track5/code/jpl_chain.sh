#!/bin/bash
# one JPL consumer at a time (JPL answers HTTP 429 above 2 concurrent requests)
PY=/c/Users/User/spherex-ml/.venv/Scripts/python.exe
cd /c/Users/User/spherex-ml/v18/track5/code
while tasklist //v 2>/dev/null | grep -q python && powershell -NoProfile -Command "if (Get-CimInstance Win32_Process -Filter \"Name='python.exe'\" | Where-Object { \$_.CommandLine -like '*partner_jpl2*' }) { exit 0 } else { exit 1 }"; do sleep 30; done
echo "$(date) partner old done" >> ../logs/jpl_chain.log
JPL_CONC=2 $PY glitch_real7.py > ../logs/glitch_real7.out 2>&1
echo "$(date) realexam7 done" >> ../logs/jpl_chain.log
while powershell -NoProfile -Command "if (Get-CimInstance Win32_Process -Filter \"Name='python.exe'\" | Where-Object { \$_.CommandLine -like '*select5*' }) { exit 0 } else { exit 1 }"; do sleep 30; done
echo "$(date) select done" >> ../logs/jpl_chain.log
JPL_CONC=2 $PY partner_jpl2.py "C:/Users/User/spherex-ml/v18/track5/specs/*.json" > ../logs/partner_new.out 2>&1
echo "$(date) partner new done" >> ../logs/jpl_chain.log
