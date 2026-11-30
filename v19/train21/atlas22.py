"""S4 (audit22 P21/P23): independent check of every SPHEREx 'changed' star with ATLAS forced photometry.

Targets (rebuilt on every pass, so new fields join as they finish):
  changed   catalogued changes (a21 rows label changed_real)
  uncat     uncatalogued changes (out/extra_uncat.json; never trained on)
  quiet     catalogued variables that did not change (catalogued_quiet)
  control   up to 300 steady stars (steady / steady_cat), seed 22 -- how often ATLAS calls a steady star "changed"
Position and visit dates come from the Track-4 label row of the same pair (star position, mean MJD of each visit).
One ATLAS task per star: mjd from (first visit - 10) to (last visit + 10).  Raw light curves -> atlas22/raw/<key>.txt.

Politeness: at most MAX_OPEN unfinished tasks (ATLAS gives each user up to 8 run slots); obeys 429 Retry-After;
deletes each task on the server after the download.  Only coordinates and dates are sent.  The API token is read from the
Windows user environment (ATLAS_API_TOKEN) and is never printed or written.
usage: atlas22.py            one pass over all current targets (resumable; state in atlas22/tasks.json)"""
import glob, json, os, sys, time, winreg
import numpy as np, requests

HERE = os.path.dirname(os.path.abspath(__file__))
A = os.path.join(HERE, "atlas22"); RAW = os.path.join(A, "raw"); os.makedirs(RAW, exist_ok=True)
STATE = os.path.join(A, "tasks.json")
BASE = "https://fallingstar-data.com/forcedphot"
MAX_OPEN, PAD = 8, 10.0
sys.argv = sys.argv[:1]
import a21_website as AW                                         # noqa: E402  (label-file locations)


def token():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as k:
            return winreg.QueryValueEx(k, "ATLAS_API_TOKEN")[0]
    except OSError:
        return os.environ.get("ATLAS_API_TOKEN")


def targets():
    """{key: dict(ra, dec, kind, mjds=[...], pairs=[(patch, pair, tA, tB, fc)])}"""
    T, labs = {}, {}

    def lab(patch):
        if patch not in labs:
            labs[patch] = np.load(AW.where(patch)[0], allow_pickle=True)
        return labs[patch]

    stts = {}

    def stt(patch):
        if patch not in stts:
            p = AW.where(patch)[1]
            stts[patch] = np.load(p, allow_pickle=True) if os.path.exists(p) else None
        return stts[patch]

    def add(key, kind, patch, pair, ra, dec, tA, tB, fc):
        t = T.setdefault(key, dict(ra=float(ra), dec=float(dec), kind=kind, mjds=[], pairs=[]))
        if kind == "changed" or (kind == "uncat" and t["kind"] != "changed"):
            t["kind"] = kind
        t["mjds"] += [float(tA), float(tB)]
        t["pairs"].append([patch, pair, float(tA), float(tB), None if fc is None or not np.isfinite(fc) else float(fc)])

    steady = []
    for f in sorted(glob.glob(os.path.join(HERE, "out", "a21_*.json"))):
        d = json.load(open(f)); patch = d["patch"]
        for r in d["rows"]:
            kind = {"changed_real": "changed", "catalogued_quiet": "quiet", "steady": "control", "steady_cat": "control"}.get(r["label"])
            if not kind:
                continue
            L = lab(patch)
            m = np.where(L["pair"].astype(str) == r["pair"])[0]
            if not len(m):
                continue
            tA, tB = L["t_A"][m[0]], L["t_B"][m[0]]          # visit times are the same for the whole pair
            if r["how"] == "star_table":                      # labelled from the star table: star position from there
                st = stt(patch)
                ms = np.where(st["pair"].astype(str) == r["pair"])[0] if st is not None else []
                if not len(ms):
                    continue
                sep = np.hypot((st["ra"][ms].astype(float) - r["ra"]) * np.cos(np.radians(r["dec"])), st["dec"][ms].astype(float) - r["dec"]) * 3600
                j = ms[int(np.argmin(sep))]
                if sep.min() > AW.STAR_MATCH:
                    continue
                ra0, de0, fc0 = st["ra"][j], st["dec"][j], st["fc_A"][j]
            else:
                ra, de = L["ra"][m].astype(float), L["dec"][m].astype(float)
                sep = np.hypot((ra - r["ra"]) * np.cos(np.radians(r["dec"])), de - r["dec"]) * 3600
                j = m[int(np.argmin(sep))]
                if sep.min() > AW.MATCH:
                    continue
                ra0, de0, fc0 = L["ra"][j], L["dec"][j], L["fc_A"][j]
            key = (r["star_uid"] or f"{patch}:{ra0:.5f}:{de0:.5f}").replace(":", "_")
            item = (key, kind, patch, r["pair"], ra0, de0, tA, tB, fc0)
            if kind == "control":
                steady.append(item)
            else:
                add(*item)
    for r in json.load(open(os.path.join(HERE, "out", "extra_uncat.json"))) if os.path.exists(os.path.join(HERE, "out", "extra_uncat.json")) else []:
        L = lab(r["patch"]); m = np.where(L["pair"].astype(str) == r["pair"])[0]
        _, _, ra, de = r["star_uid"].split(":")
        sep = np.hypot((L["ra"][m].astype(float) - float(ra)) * np.cos(np.radians(float(de))), L["dec"][m].astype(float) - float(de)) * 3600
        j = m[int(np.argmin(sep))]
        add(r["star_uid"].replace(":", "_"), "uncat", r["patch"], r["pair"], ra, de, L["t_A"][j], L["t_B"][j], r.get("fc"))
    rng = np.random.default_rng(22)
    keys = sorted({s[0] for s in steady} - set(T))
    # keep the controls chosen in earlier passes (new fields add steady stars; re-drawing would drop fetched ones)
    prev = os.path.join(A, "targets.json")
    keep = [k for k, t in (json.load(open(prev)).items() if os.path.exists(prev) else []) if t.get("kind") == "control" and k in set(keys)]
    rest = [k for k in keys if k not in set(keep)]
    rng.shuffle(rest); pick = set(keep[:300] + rest[:max(0, 300 - len(keep))])
    for s in steady:
        if s[0] in pick:
            add(*s)
    return T


class _Safe:
    """requests.Session wrapper: a dropped internet connection waits and retries instead of crashing the pass."""
    def __init__(self, s):
        self.s = s

    def __getattr__(self, verb):
        def call(*a, **k):
            for t in range(30):
                try:
                    return getattr(self.s, verb)(*a, **k)
                except (requests.ConnectionError, requests.Timeout) as e:
                    print(time.strftime("%H:%M:%S"), "network", type(e).__name__, "- retry in 60 s", flush=True)
                    if os.path.exists(os.path.join(HERE, "queue22.stop")):
                        raise
                    time.sleep(60)
            return getattr(self.s, verb)(*a, **k)
        return call


def main():
    tok = token()
    if not tok:
        print("no ATLAS token"); return
    H = {"Authorization": f"Token {tok}", "Accept": "application/json"}
    T = targets()
    S = json.load(open(STATE)) if os.path.exists(STATE) else {}
    todo = [k for k in sorted(T, key=lambda k: ("changed", "uncat", "quiet", "control").index(T[k]["kind"]))
            if not os.path.exists(os.path.join(RAW, f"{k}.txt")) and S.get(k, {}).get("status") != "error"]
    print(time.strftime("%H:%M:%S"), "targets", len(T), {k: sum(t["kind"] == k for t in T.values()) for k in ("changed", "uncat", "quiet", "control")},
          "to fetch", len(todo), flush=True)
    json.dump({k: dict(T[k], **{x: S.get(k, {}).get(x) for x in ("status",)}) for k in T}, open(os.path.join(A, "targets.json"), "w"))
    s0 = requests.Session(); s0.headers.update(H); s = _Safe(s0)
    open_tasks = {k: v["url"] for k, v in S.items() if v.get("status") == "queued"}
    i = 0
    while todo or open_tasks:
        if os.path.exists(os.path.join(HERE, "queue22.stop")):          # queue asked to stop: state is saved, resumes later
            json.dump(S, open(STATE, "w")); print(time.strftime("%H:%M:%S"), "stop requested; open tasks kept", len(open_tasks), flush=True); return
        while todo and len(open_tasks) < MAX_OPEN:
            k = todo.pop(0)
            if k in open_tasks:
                continue
            t = T[k]
            r = s.post(f"{BASE}/queue/", data={"ra": t["ra"], "dec": t["dec"], "mjd_min": min(t["mjds"]) - PAD,
                                                "mjd_max": max(t["mjds"]) + PAD, "send_email": False}, timeout=120)
            if r.status_code == 201:
                open_tasks[k] = r.json()["url"]; S[k] = dict(status="queued", url=open_tasks[k])
            elif r.status_code == 429:
                todo.insert(0, k); time.sleep(int(r.headers.get("Retry-After", 30))); break
            else:
                S[k] = dict(status="error", msg=f"submit HTTP {r.status_code}")
            json.dump(S, open(STATE, "w"))
        time.sleep(15)
        for k, url in list(open_tasks.items()):
            r = s.get(url, timeout=120)
            if r.status_code == 429:
                time.sleep(int(r.headers.get("Retry-After", 30))); break
            if r.status_code != 200:
                if r.status_code == 404:
                    del open_tasks[k]; S[k] = dict(status="lost"); todo.append(k)
                continue
            J = r.json()
            if not J.get("finishtimestamp"):
                continue
            if J.get("error_msg"):
                S[k] = dict(status="error", msg=J["error_msg"][:200])
            else:
                res = s.get(J["result_url"], timeout=300)
                if res.ok:
                    open(os.path.join(RAW, f"{k}.txt"), "w", encoding="utf-8").write(res.text)
                    S[k] = dict(status="done"); i += 1
                else:
                    continue
            s.delete(url, timeout=120)
            del open_tasks[k]
            json.dump(S, open(STATE, "w"))
        if i and i % 25 == 0:
            print(time.strftime("%H:%M:%S"), "fetched", i, "left", len(todo), "open", len(open_tasks), flush=True)
    json.dump(S, open(STATE, "w"))
    print(time.strftime("%H:%M:%S"), "ATLAS PASS DONE fetched", i, flush=True)


if __name__ == "__main__":
    main()
