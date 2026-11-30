"""Run build_patch.py over all patches, 8 at a time, waiting for each patch's catalogue file."""
import glob, os, subprocess, sys, time
from concurrent.futures import ThreadPoolExecutor
HERE = os.path.dirname(os.path.abspath(__file__))
FULL = os.path.join(r"C:/Users/User/spherex-ml", "v16", "sandbox_v16", "mlsandbox", "fullcache")
PY = os.path.join(r"C:/Users/User/spherex-ml", ".venv", "Scripts", "python.exe")
args = [a for a in sys.argv[1:] if not a.startswith("--")]
names = args or sorted((len(os.listdir(os.path.join(FULL, n))), n) for n in os.listdir(FULL) if os.path.exists(os.path.join(FULL, n, "rows.json")))
names = [n if isinstance(n, str) else n[1] for n in names][::-1]          # biggest first
def one(p):
    if os.path.exists(os.path.join(HERE, "logs", f"{p}.json")) and "--force" not in sys.argv:
        return f"{p} done"
    for _ in range(720):
        if os.path.exists(os.path.join(HERE, "catalogs", f"{p}.json")):
            break
        time.sleep(10)
    with open(os.path.join(HERE, "logs", f"{p}.out"), "w") as f:
        r = subprocess.run([PY, os.path.join(HERE, "build_patch.py"), p], stdout=f, stderr=subprocess.STDOUT)
    tail = open(os.path.join(HERE, "logs", f"{p}.out")).read().strip().splitlines()[-1:]
    return f"{p} rc={r.returncode} {tail}"
os.makedirs(os.path.join(HERE, "logs"), exist_ok=True)
with ThreadPoolExecutor(8) as ex:
    for m in ex.map(one, [n for n in names if n != "--force"]):
        print(time.strftime("%H:%M:%S"), m, flush=True)
