"""New v19 fields, one after another as their download finishes (dl21.py runs separately):
cache/<f>/rows.json -> cat21.py (label catalogues) -> build21.py (Track 4 labels + star table) -> a21_website.py
(website path, all/blue/red stacks).  Logs in logs/run21_<f>.out.  usage: run21.py [field ...]"""
import json, os, subprocess, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import catfix22 as CF                                    # noqa: E402  (catalogue completeness check)
ML_PY = r"C:/Users/User/spherex-ml/.venv/Scripts/python.exe"
REPO_PY = r"C:/Users/User/spherex-lens/.venv/Scripts/python.exe"
F = [f["name"] for f in json.load(open(os.path.join(HERE, "fields21.json")))]
names = sys.argv[1:] or F
os.makedirs(os.path.join(HERE, "logs"), exist_ok=True)
env = dict(os.environ, OMP_NUM_THREADS="2", OPENBLAS_NUM_THREADS="2", MKL_NUM_THREADS="2")


def step(name, args, py, cwd):
    with open(os.path.join(HERE, "logs", f"run21_{name}.out"), "a") as f:
        f.write(f"\n=== {time.strftime('%H:%M:%S')} {' '.join(args)}\n"); f.flush()
        r = subprocess.run([py] + args, stdout=f, stderr=subprocess.STDOUT, cwd=cwd, env=env)
    return r.returncode


for n in names:
    rows = os.path.join(HERE, "cache", n, "rows.json")
    for _ in range(100000):
        if os.path.exists(rows):
            break
        time.sleep(30)
    J = json.load(open(rows))
    if len(J.get("rows") or []) < 30:
        print(time.strftime("%H:%M:%S"), n, "skip:", J.get("note") or f"{len(J.get('rows') or [])} exposures", flush=True); continue
    t0 = time.time()
    rc = [step(n, [os.path.join(HERE, "cat21.py"), n], ML_PY, HERE)]
    cfn = os.path.join(HERE, "catalogs", f"{n}.json")
    for k in range(3):                                   # incomplete catalogue (outage) -> wrong labels: fetch again
        miss = CF.problems(json.load(open(cfn))) if os.path.exists(cfn) else ["no catalogue"]
        if not miss:
            break
        with open(os.path.join(HERE, "logs", f"run21_{n}.out"), "a") as f:
            f.write(f"catalogue incomplete {miss}; retry {k + 1}/3 in 5 min\n")
        os.makedirs(CF.BAD, exist_ok=True)
        if os.path.exists(cfn):
            os.replace(cfn, os.path.join(CF.BAD, f"{n}.{time.strftime('%Y%m%d%H%M%S')}.json"))
        time.sleep(300)
        rc.append(step(n, [os.path.join(HERE, "cat21.py"), n], ML_PY, HERE))
    miss = CF.problems(json.load(open(cfn))) if os.path.exists(cfn) else ["no catalogue"]
    if miss:                                             # no labels from an incomplete catalogue (queue marks it failed)
        print(time.strftime("%H:%M:%S"), n, "CATALOGUE INCOMPLETE, no labels built", miss, flush=True); continue
    if not os.path.exists(os.path.join(HERE, "realexam21", f"{n}.npz")):
        rc.append(step(n, [os.path.join(HERE, "build21.py"), n], ML_PY, HERE))
    if os.path.exists(os.path.join(HERE, "realexam21", f"{n}.npz")):
        rc.append(step(n, [os.path.join(HERE, "a21_website.py"), n], REPO_PY, r"C:/Users/User/spherex-lens"))
    tail = open(os.path.join(HERE, "logs", f"run21_{n}.out")).read().strip().splitlines()[-1:]
    print(time.strftime("%H:%M:%S"), n, "rc", rc, f"{time.time() - t0:.0f}s", tail, flush=True)
print("RUN21 DONE", flush=True)
