"""Catalogue completeness check + repair (internet / archive outages on 28 Nov 2026 left some catalogues partly empty).

A field whose label catalogues are incomplete gets wrong labels: a known variable with a missing catalogue looks
'uncatalogued' (audit22 P21), and with no Gaia list there are no stars at all (build21 crashed).
  problems(J)            list of failed catalogue queries in a catalogs/<f>.json dict ([] = complete)
  catfix22.py scan       list incomplete fields
  catfix22.py redo       for every incomplete field not being worked on right now: move its catalogue to catalogs_bad/,
                         remove its labels and everything made from them (realexam21, startables21, out/a21_, p22_,
                         c22_null_, failed markers) so queue22 rebuilds it from a fresh catalogue.  Cut-outs are kept."""
import glob, json, os, shutil, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
CAT, BAD = os.path.join(HERE, "catalogs"), os.path.join(HERE, "catalogs_bad")


def _bad(v):
    v = str(v)
    return v == "unavailable" or v.startswith("failed")


def problems(J):
    s = J.get("status") or {}
    rs = s.get("repo")
    out = []
    if not isinstance(rs, dict):
        out.append(f"repo:{rs}")
    else:
        out += [f"repo_{k}:{rs.get(k)}" for k in ("gaia", "wise", "vsx") if _bad(rs.get(k))]
    out += [f"{k}:{str(s.get(k))[:40]}" for k in ("vsx", "asassn", "gvari", "wvar") if _bad(s.get(k)) or k not in s]
    return out


def scan():
    B = {}
    for fn in sorted(glob.glob(os.path.join(CAT, "*.json"))):
        try:
            p = problems(json.load(open(fn)))
        except Exception as e:
            p = [f"unreadable {type(e).__name__}"]
        if p:
            B[os.path.basename(fn)[:-5]] = p
    return B


def busy(n):
    return [c for c in glob.glob(os.path.join(HERE, "claims", f"*_{n}.lock"))]


def redo():
    os.makedirs(BAD, exist_ok=True)
    B = scan(); done, skipped = [], []
    for n in B:
        if busy(n):
            skipped.append(n); continue
        stamp = time.strftime("%Y%m%d%H%M%S")
        shutil.move(os.path.join(CAT, f"{n}.json"), os.path.join(BAD, f"{n}.{stamp}.json"))
        for p in [os.path.join(HERE, "realexam21", f"{n}.npz"), os.path.join(HERE, "startables21", f"{n}.npz"),
                  os.path.join(HERE, "out", f"a21_{n}.json"), os.path.join(HERE, "out", f"p22_{n}.json"),
                  os.path.join(HERE, "out", f"c22_null_{n}.json")] + \
                 glob.glob(os.path.join(HERE, "claims", f"*_{n}.failed")):
            if os.path.exists(p):
                os.remove(p)
        done.append(n)
    print(f"redo {len(done)} fields; skipped (being worked on now) {len(skipped)}: {skipped}")
    return done, skipped


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "scan"
    if cmd == "redo":
        redo()
    else:
        B = scan(); print(len(B), "incomplete")
        for n, p in B.items():
            print(n, p)
