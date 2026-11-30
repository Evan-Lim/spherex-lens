"""Pull S8 fields downloaded on the Azure VM into the local cache, so the local queue labels them.

Every PERIOD seconds: list VM fields with cache/<f>/rows.json that are missing here; stream their cut-outs as one tar
over ssh (rows.json excluded); then write each rows.json LAST, with the file paths rewritten to this computer (the
queue's 'proc' stage starts a field only when rows.json exists, so it never sees a half-copied field).
Stops when the VM log says ALL DONE and nothing is left to copy, or when queue22.stop exists.
usage: python sync_s8.py [--once]"""
import os as _os, sys as _sys; _sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))  # run from experiments/: modules and data live in train21/
import json, os, subprocess, sys, time

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))   # experiments/ -> train21/; CACHE = os.path.join(HERE, "cache")
VM = "azureuser@" + os.environ.get("S8_VM", "85.211.199.72")   # Malaysia West (default) or India South Central
KEY = os.path.expanduser(r"~/.ssh/spherex_azure")
SSH = ["ssh", "-i", KEY, "-o", "ConnectTimeout=30", "-o", "ServerAliveInterval=30", VM]
REMOTE = "/home/azureuser/s8/train21/cache/"
PERIOD = 300


def log(m):
    print(time.strftime("%H:%M:%S"), m, flush=True)


def one_pass():
    r = subprocess.run(SSH + ["cd ~/s8/train21/cache && ls -d */rows.json 2>/dev/null | cut -d/ -f1; grep -c 'ALL DONE' ~/s8/dl.log || true"],
                       capture_output=True, text=True, timeout=300)
    if r.returncode not in (0, 1):                        # ssh failed (e.g. home IP changed -> Azure firewall blocks it)
        log(f"VM not reachable (ssh rc {r.returncode}): {r.stderr.strip()[:120]}"); return False
    lines = r.stdout.split()
    done_flag = bool(lines) and lines[-1].isdigit() and int(lines[-1]) > 0
    names = [x for x in lines if not x.isdigit()]
    todo = [n for n in names if not os.path.exists(os.path.join(CACHE, n, "rows.json"))]
    for i in range(0, len(todo), 5):                       # 5 fields per tar stream (20 = ~440 MB broke on Wi-Fi drops)
        batch = todo[i:i + 5]
        cmd = SSH + [f"cd ~/s8/train21/cache && tar cf - --exclude=rows.json {' '.join(batch)}"]
        p1 = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        p2 = subprocess.run(["tar", "xf", "-", "-C", CACHE.replace("\\", "/")], stdin=p1.stdout, capture_output=True, text=True)
        p1.wait()
        if p1.returncode or p2.returncode:                 # skip this batch, keep going with the next ones
            log(f"tar failed for {batch}: ssh rc {p1.returncode} {p1.stderr.read()[-150:]!r} tar rc {p2.returncode} {p2.stderr[-150:]!r}")
            continue
        for n in batch:
            rj = subprocess.run(SSH + [f"cat ~/s8/train21/cache/{n}/rows.json"], capture_output=True, text=True, timeout=120)
            if rj.returncode:
                continue
            J = json.loads(rj.stdout)
            ok = True
            for row in J.get("rows") or []:
                fn = os.path.join(CACHE, n, os.path.basename(row["file"]))
                if not os.path.exists(fn):
                    ok = False; break
                row["file"] = fn
            if not ok:
                log(f"{n}: a cut-out is missing, retry next pass"); continue
            tmp = os.path.join(CACHE, n, "rows.json.tmp")
            json.dump(J, open(tmp, "w"), indent=0); os.replace(tmp, os.path.join(CACHE, n, "rows.json"))
        log(f"copied {len(batch)} fields ({batch[0]} .. {batch[-1]})")
    return done_flag and not todo


if __name__ == "__main__":
    while True:
        if os.path.exists(os.path.join(HERE, "queue22.stop")):
            log("stop file"); break
        try:
            if one_pass():
                log("VM finished and everything is copied"); break
        except Exception as e:
            log(f"pass failed: {type(e).__name__}: {e}")
        if "--once" in sys.argv:
            break
        time.sleep(PERIOD)
