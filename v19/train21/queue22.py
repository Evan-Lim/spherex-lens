"""One self-resuming job queue for the v19 data round (audit22 P30).

Replaces the hand-started dl21 / run21 streams, which (a) all stopped when the computer session ended and (b) could overlap
and fetch the same field twice.  Every task is claimed with a lock file holding the worker's PID, so a field is only ever
worked on once; a claim whose process is gone is taken over.  Every stage is skipped when its output already exists, so
running the queue again simply continues.

Stages per field (fields21.json order):
  dl    dl21.py <f>   -> cache/<f>/rows.json                     (S3 download, threads inside)
  proc  run21.py <f>  -> out/a21_<f>.json                         (catalogues, Track-4 labels, website path all/blue/red)
  plant plant22.py <f> -> out/p22_<f>.json                      (S2 planted changes; also the 42 old patches)
  null  c22_null.py <f> -> out/c22_null_<f>.json                 (S5 website-mode fake test, ~120 new fields)
Aux jobs (one at a time, repeated while fields finish): extra_uncat.py (S1), atlas22.py (S4).

usage:
  queue22.py run [--dl 6] [--proc 3] [--plant 2] [--null 1]   run here until nothing is left (or queue22.stop exists)
  queue22.py ensure                    start a detached 'run' unless one is alive (used by the Windows scheduled task)
  queue22.py status                    counts per stage
  queue22.py stop                      ask workers to finish their current task and exit
"""
import ctypes, json, os, shutil, subprocess, sys, threading, time

HERE = os.path.dirname(os.path.abspath(__file__))
PY = os.path.join(r"C:/Users/User/spherex-ml/.venv/Scripts", "python.exe")
PYW = os.path.join(r"C:/Users/User/spherex-ml/.venv/Scripts", "pythonw.exe")
CLAIMS = os.path.join(HERE, "claims"); LOGS = os.path.join(HERE, "logs")
PIDFILE, STOP = os.path.join(HERE, "queue22.pid"), os.path.join(HERE, "queue22.stop")
MIN_FREE_GB = 5.0                                      # pause new work below this much free disk
NOWIN = 0x08000000                                    # CREATE_NO_WINDOW: no console pop-ups under the scheduled task
os.makedirs(CLAIMS, exist_ok=True); os.makedirs(LOGS, exist_ok=True)
LOG_LOCK = threading.Lock()


def alive(pid):
    """Is a process with this PID running?  (os.kill(pid, 0) would TERMINATE it on Windows.)"""
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return False
    k = ctypes.windll.kernel32
    h = k.OpenProcess(0x1000, False, pid)              # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return False
    code = ctypes.c_ulong()
    ok = k.GetExitCodeProcess(h, ctypes.byref(code)); k.CloseHandle(h)
    return bool(ok) and code.value == 259              # STILL_ACTIVE


def log(msg):
    with LOG_LOCK, open(os.path.join(LOGS, "queue22.log"), "a") as f:
        f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + msg + "\n")


REPO_PY = r"C:/Users/User/spherex-lens/.venv/Scripts/python.exe"
REPO = r"C:/Users/User/spherex-lens"
OLD = sorted(json.load(open(r"C:/Users/User/spherex-ml/v18/track4/sia/listing.json")))   # the 42 Track-4 patches


def null_fields():
    """S5 fake-test fields (same rule as c22_null.null_fields): every 8th training and every 2nd locked-test new field."""
    F = json.load(open(os.path.join(HERE, "fields21.json")))
    test = set(json.load(open(os.path.join(HERE, "test22.json")))["test"])
    new = [f["name"] for f in F if f["kind"] in ("lpv2", "lpv1", "rrl", "yso2", "gc2", "rand")]
    out = [n for n in new if n not in test][::8] + [n for n in new if n in test][::2]
    # S8 fields: same rule, with the S8 locked test set
    p23 = os.path.join(HERE, "test23.json")
    if os.path.exists(p23):
        t23 = set(json.load(open(p23))["test"])
        s8 = [f["name"] for f in F if f["kind"] in ("rr3", "eb", "cep", "yso3", "gc3", "blz2")]
        out += [n for n in s8 if n not in t23][::8] + [n for n in s8 if n in t23][::2]
    return sorted(out)


def fields(stage=None):
    F = [f["name"] for f in json.load(open(os.path.join(HERE, "fields21.json")))]
    if stage == "plant":
        return OLD + F
    if stage == "null":
        return null_fields()
    return F


def rows_ok(n):
    p = os.path.join(HERE, "cache", n, "rows.json")
    if not os.path.exists(p):
        return None
    try:
        return len(json.load(open(p)).get("rows") or []) >= 30
    except Exception:
        return None


STAGES = {
    "dl": dict(ready=lambda n: True,
               done=lambda n: os.path.exists(os.path.join(HERE, "cache", n, "rows.json")),
               cmd=lambda n: [PY, os.path.join(HERE, "dl21.py"), n]),
    "proc": dict(ready=lambda n: rows_ok(n) is True,
                 done=lambda n: os.path.exists(os.path.join(HERE, "out", f"a21_{n}.json")) or rows_ok(n) is False
                 or os.path.exists(os.path.join(HERE, "claims", f"proc_{n}.failed")),
                 cmd=lambda n: [PY, os.path.join(HERE, "run21.py"), n]),
    "plant": dict(ready=lambda n: os.path.exists(os.path.join(HERE, "out", f"a21_{n}.json")),
                  done=lambda n: os.path.exists(os.path.join(HERE, "out", f"p22_{n}.json"))
                  or os.path.exists(os.path.join(HERE, "claims", f"plant_{n}.failed"))
                  or (n not in OLD and rows_ok(n) is False),
                  cmd=lambda n: [REPO_PY, os.path.join(HERE, "plant22.py"), n], cwd=REPO),
}
# User decision (29 Nov 2026): no planted changes in v19 (plant22/plant23 failed the look-alike test) -> no 'plant' stage.
STAGES.pop("plant")
STAGES |= {
    "null": dict(ready=lambda n: os.path.exists(os.path.join(HERE, "out", f"a21_{n}.json")),
                 done=lambda n: os.path.exists(os.path.join(HERE, "out", f"c22_null_{n}.json"))
                 or os.path.exists(os.path.join(HERE, "claims", f"null_{n}.failed")) or rows_ok(n) is False,
                 cmd=lambda n: [REPO_PY, os.path.join(HERE, "c22_null.py"), n], cwd=REPO,
                 env={"SPHEREX_DETECTION_STACKS": "all,blue,red"}),
}


def claim(stage, n):
    p = os.path.join(CLAIMS, f"{stage}_{n}.lock")
    for _ in range(2):
        try:
            fd = os.open(p, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(fd, str(os.getpid()).encode()); os.close(fd)
            return p
        except FileExistsError:
            try:
                pid = open(p).read().strip()
            except OSError:
                pid = ""
            if alive(pid):
                return None
            try:
                os.remove(p)                           # stale claim of a stopped worker: take it over
            except OSError:
                return None
    return None


def worker(stage, wid):
    S = STAGES[stage]; idle = 0; low = False
    while not os.path.exists(STOP):
        free = shutil.disk_usage(HERE).free / 1e9
        if free < MIN_FREE_GB:                         # disk nearly full (other projects too): start nothing new, wait
            if not low:
                log(f"{stage}{wid} paused: only {free:.1f} GB free (< {MIN_FREE_GB})"); low = True
            time.sleep(60); continue
        if low:
            log(f"{stage}{wid} resumed: {free:.1f} GB free"); low = False
        task = None
        for n in fields(stage):
            if S["done"](n) or not S["ready"](n):
                continue
            c = claim(stage, n)
            if c:
                task = (n, c); break
        if task is None:
            pending = [n for n in fields(stage) if not S["done"](n)]
            if not pending:
                log(f"{stage}{wid} nothing left"); return
            idle += 1
            time.sleep(30)                             # waiting for downloads to feed 'proc'
            continue
        n, c = task; t0 = time.time()
        try:
            with open(os.path.join(LOGS, f"q_{stage}_{n}.out"), "a") as f:
                rc = subprocess.run(S["cmd"](n), stdout=f, stderr=subprocess.STDOUT, cwd=S.get("cwd", HERE),
                                    env=dict(os.environ, **S.get("env", {})), creationflags=NOWIN).returncode
            ok = S["done"](n)
            if stage != "dl" and not ok:
                open(os.path.join(CLAIMS, f"{stage}_{n}.failed"), "w").write(f"rc {rc}")   # don't retry forever
            log(f"{stage}{wid} {n} rc {rc} {'ok' if ok else 'FAILED'} {time.time() - t0:.0f}s")
        finally:
            try:
                os.remove(c)
            except OSError:
                pass


AUX = [  # one-at-a-time jobs that re-scan everything finished so far; repeated until the field stages are done
    [PY, os.path.join(HERE, "extra_uncat.py")],      # S1: uncatalogued changes of the finished fields
    [PY, os.path.join(HERE, "atlas22.py")],          # S4: ATLAS light curves for every changed / control star
]


def aux_loop():
    while not os.path.exists(STOP):
        for cmd in AUX:
            t0 = time.time()
            with open(os.path.join(LOGS, f"q_aux_{os.path.basename(cmd[1])[:-3]}.out"), "a") as f:
                f.write(f"\n=== {time.strftime('%Y-%m-%d %H:%M:%S')}\n"); f.flush()
                rc = subprocess.run(cmd, stdout=f, stderr=subprocess.STDOUT, cwd=HERE, creationflags=NOWIN).returncode
            log(f"aux {os.path.basename(cmd[1])} rc {rc} {time.time() - t0:.0f}s")
        if all(S["done"](n) for s, S in STAGES.items() for n in fields(s)):
            log("aux: field stages complete, last pass done"); return
        for _ in range(60):
            if os.path.exists(STOP):
                return
            time.sleep(10)


def run(ndl, nproc, nplant, nnull=1):
    if os.path.exists(PIDFILE) and alive(open(PIDFILE).read().strip()) and open(PIDFILE).read().strip() != str(os.getpid()):
        print("queue already running"); return
    open(PIDFILE, "w").write(str(os.getpid()))
    log(f"queue start pid {os.getpid()} dl {ndl} proc {nproc} plant {nplant} null {nnull}")
    ts = [threading.Thread(target=worker, args=("dl", i), daemon=True) for i in range(ndl)] + \
         [threading.Thread(target=worker, args=("proc", i), daemon=True) for i in range(nproc)] + \
         [threading.Thread(target=worker, args=("plant", i), daemon=True) for i in range(nplant) if "plant" in STAGES] + \
         [threading.Thread(target=worker, args=("null", i), daemon=True) for i in range(nnull)] + \
         [threading.Thread(target=aux_loop, daemon=True)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    log("queue end"); os.remove(PIDFILE)


def status():
    out = {}
    for s, S in STAGES.items():
        F = fields(s)
        out[s] = dict(done=sum(S["done"](n) for n in F), total=len(F),
                      running=sum(os.path.exists(os.path.join(CLAIMS, f"{s}_{n}.lock")) for n in F))
    out["failed"] = sorted(f[:-7] for f in os.listdir(CLAIMS) if f.endswith(".failed"))
    if os.path.exists(os.path.join(HERE, "atlas22", "tasks.json")):
        T = json.load(open(os.path.join(HERE, "atlas22", "tasks.json")))
        out["atlas"] = {k: sum(v.get("status") == k for v in T.values()) for k in ("done", "queued", "error")}
    pid = open(PIDFILE).read().strip() if os.path.exists(PIDFILE) else None
    out["queue_alive"] = bool(pid and alive(pid))
    out["disk_free_gb"] = round(shutil.disk_usage(HERE).free / 1e9, 1)
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "status"
    arg = lambda k, d: int(sys.argv[sys.argv.index(k) + 1]) if k in sys.argv else d
    if cmd == "run":
        if os.path.exists(STOP):
            os.remove(STOP)
        run(arg("--dl", 0), arg("--proc", 7), arg("--plant", 0), arg("--null", 1))   # 29 Nov: Azure VM downloads (sync_s8.py); laptop labels
    elif cmd == "ensure":
        pid = open(PIDFILE).read().strip() if os.path.exists(PIDFILE) else None
        if os.path.exists(STOP) or (pid and alive(pid)):
            sys.exit(0)
        subprocess.Popen([PYW, os.path.abspath(__file__), "run"], cwd=HERE, creationflags=NOWIN | 0x00000008)  # DETACHED
    elif cmd == "stop":
        open(STOP, "w").write("stop"); print("stop requested")
    else:
        status()
