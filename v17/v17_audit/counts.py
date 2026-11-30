import json, sys, io, requests, concurrent.futures as cf
D=sys.argv[1]; P=json.load(open(D+"/patches.json")); R=4.8  # arcmin (0.16 deg patch)
V="https://vizier.cfa.harvard.edu/viz-bin/asu-tsv"
def viz(src, ra, dec, extra=None):
    p={"-source":src,"-c":f"{ra} {dec}","-c.rm":R,"-out.max":"99999","-out":"_r"}
    if extra: p.update(extra)
    t=requests.get(V,params=p,timeout=120).text
    rows=[l for l in t.splitlines() if l and not l.startswith("#")]
    return max(0,len(rows)-3)  # header, units, dashes
def vsx_ogle(ra,dec):
    p={"-source":"B/vsx/vsx","-c":f"{ra} {dec}","-c.rm":R,"-out.max":"99999","-out":"Name,max,min,Type"}
    t=requests.get(V,params=p,timeout=120).text
    rows=[l.split("\t") for l in t.splitlines() if l and not l.startswith("#")][3:]
    big=sum(1 for r in rows if len(r)>2 and r[1].strip() and r[2].strip() and _f(r[2])-_f(r[1])>=0.25)
    return len(rows), sum(1 for r in rows if r and "OGLE" in r[0]), big
def _f(s):
    try: return float(s.strip().split()[0].lstrip("(<>"))
    except: return 0.0
G="https://gea.esac.esa.int/tap-server/tap/sync"
def gaia(ra,dec):
    out=[]
    for cut in ("", " AND g.phot_g_mean_mag < 17"):
      q=f"""SELECT COUNT(*) AS n FROM gaiadr3.vari_classifier_result AS v JOIN gaiadr3.gaia_source AS g ON g.source_id=v.source_id
    WHERE 1=CONTAINS(POINT('ICRS',g.ra,g.dec),CIRCLE('ICRS',{ra},{dec},{R/60})){cut}"""
      t=requests.post(G,data=dict(REQUEST="doQuery",LANG="ADQL",FORMAT="csv",QUERY=q),timeout=180).text.splitlines()
      out.append(t[1] if len(t)>1 and t[0].strip()=="n" else "err")
    return "/".join(out)
def one(name):
    ra,dec,_=P[name]; out={"patch":name}
    try: out["vsx_all"],out["vsx_ogle"],out["vsx_amp>=0.25mag"]=vsx_ogle(ra,dec)
    except Exception as e: out["vsx_all"]=f"err {e.__class__.__name__}"
    try: out["asassn"]=viz("II/366/catv2021",ra,dec)
    except Exception as e: out["asassn"]="err"
    try: out["gaia_var(all,G<17)"]=gaia(ra,dec)
    except Exception as e: out["gaia_var(all,G<17)"]="err"
    return out
with cf.ThreadPoolExecutor(2) as ex: res=list(ex.map(one,sorted(P)))
json.dump(res,open(D+"/counts.json","w"),indent=1)
for r in res: print(r)
