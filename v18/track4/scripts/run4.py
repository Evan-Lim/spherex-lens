"""Run build4.py over patches, N at a time, each waiting for its download (cache/<patch>/rows.json) and, for bulge-area
patches, for ogle/ogle_extra_stars.csv.  usage: run4.py N [--sigma S] patch ...  (skips patches with a finished log unless --force)"""
import os, subprocess, sys, time
from concurrent.futures import ThreadPoolExecutor
SCR = os.path.dirname(os.path.abspath(__file__)); T4 = os.path.dirname(SCR)
PY = os.path.join(r"C:/Users/User/spherex-ml", ".venv", "Scripts", "python.exe")
N = int(sys.argv[1]); rest = sys.argv[2:]
extra = []
if "--sigma" in rest:
    i = rest.index("--sigma"); extra = rest[i:i + 2]; rest = rest[:i] + rest[i + 2:]
force = "--force" in rest; nophase = ["--nophase"] if "--nophase" in rest else []; names = [a for a in rest if not a.startswith("--")]
BULGE = {"Baades_Window", "Bulge_East", "Bulge_North", "Bulge_Plaut", "Bulge_South", "Bulge_West", "SgrA_star", "Ophiuchus_Plane",
         "M22", "M4", "M55", "Lagoon_M8"}
sub = "build" + ("" if not extra else f"_sig{float(extra[1]):g}")
def one(p):
    if os.path.exists(os.path.join(T4, "logs", sub, f"{p}.json")) and not force:
        return f"{p} done"
    for _ in range(2000):
        ok = os.path.exists(os.path.join(T4, "cache", p, "rows.json"))
        if p in BULGE:
            ok &= os.path.exists(os.path.join(T4, "ogle", "ogle_extra_stars.csv"))
        if ok:
            break
        time.sleep(30)
    os.makedirs(os.path.join(T4, "logs", "out"), exist_ok=True)
    with open(os.path.join(T4, "logs", "out", f"{p}{'_'.join([''] + extra)}.out"), "w") as f:
        r = subprocess.run([PY, os.path.join(SCR, "build4.py"), p, *extra, *nophase], stdout=f, stderr=subprocess.STDOUT)
    tail = open(f.name).read().strip().splitlines()[-1:]
    return f"{p} rc={r.returncode} {tail}"
with ThreadPoolExecutor(N) as ex:
    for m in ex.map(one, names):
        print(time.strftime("%H:%M:%S"), m[:400], flush=True)
print("RUN4 DONE", flush=True)
