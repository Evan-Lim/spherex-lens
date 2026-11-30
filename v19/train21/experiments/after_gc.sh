cd /c/Users/User/spherex-ml/v19/train21
until grep -q "RUN21 DONE" logs/run21_gcA.log && grep -q "RUN21 DONE" logs/run21_gcB.log; do sleep 60; done
echo DATA DONE $(date +%H:%M); grep -h -E "skip|FAILED|rc \[[^]]*[1-9]" logs/run21_gc*.log logs/dl21_gc*.log
ls out | grep -c "a21_GC_"
../../.venv/Scripts/python.exe train21.py --tag cand22 > logs/train_cand22.log 2>&1; echo TRAIN EXIT $? $(date +%H:%M)
../../.venv/Scripts/python.exe check_fair.py cand22 > logs/fair_cand22.log 2>&1
../../.venv/Scripts/python.exe boot_fair.py cand22 >> logs/fair_cand22.log 2>&1
../../.venv/Scripts/python.exe gc_check.py cand22 >> logs/fair_cand22.log 2>&1
cat logs/fair_cand22.log; echo ALL DONE $(date +%H:%M)
