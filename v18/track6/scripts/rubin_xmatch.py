"""Track6 Task A: cross-match realexam7 labelled stars against public Rubin/LSST alert brokers.
Brokers queried anonymously: Fink/LSST REST (api.lsst.fink-portal.org), ALeRCE TAP (tap.alerce.online, sid=1 LSST DIA objects),
ANTARES REST (api.antares.noirlab.edu; loci with survey LSST). Radius 3 arcsec."""
import sys, json, time, numpy as np, pandas as pd, requests, pyvo
sys.path.insert(0,'C:/Users/User/spherex-ml/v18/track6/scripts')
from load_labels import labels, visits
BASE='C:/Users/User/spherex-ml/v18/track6'
R=3.0
L=labels(); L=L[L.label4.isin(['changed_real','steady','catalogued_quiet'])].copy()
S=requests.Session()
tap=pyvo.dal.TAPService('https://tap.alerce.online/tap')
cols='r:diaObjectId,r:diaSourceId,r:ra,r:dec,r:midpointMjdTai,r:band,r:psfFlux,r:psfFluxErr,r:scienceFlux,r:scienceFluxErr,r:templateFlux,r:snr,r:reliability,r:pixelFlags_saturated'
def fink(ra,dec):
    for k in range(3):
        try:
            r=S.post('https://api.lsst.fink-portal.org/api/v1/conesearch',json={'ra':float(ra),'dec':float(dec),'radius':R,'kind':'across','n':100,'columns':cols},timeout=180)
            if r.status_code==200: return r.json()
        except Exception as e: pass
        time.sleep(5)
    return None
def fink_sources(oid):
    r=S.post('https://api.lsst.fink-portal.org/api/v1/sources',json={'diaObjectId':str(oid),'columns':cols},timeout=180)
    return r.json() if r.status_code==200 else []
def alerce(ra,dec):
    q=f"SELECT oid,sid,meanra,meandec,firstmjd,lastmjd,n_det FROM alerce_tap.object WHERE sid=1 AND 1=CONTAINS(POINT('ICRS',meanra,meandec),CIRCLE('ICRS',{ra},{dec},{R/3600}))"
    try: t=tap.run_sync(q,timeout=120).to_table(); return [dict(zip(t.colnames,[x.item() if hasattr(x,'item') else x for x in row])) for row in t]
    except Exception as e: return None
def antares(ra,dec):
    d=R/3600; dra=d/np.cos(np.radians(dec))
    es={"query":{"bool":{"filter":[{"range":{"ra":{"gte":ra-dra,"lte":ra+dra}}},{"range":{"dec":{"gte":dec-d,"lte":dec+d}}}]}}}
    try:
        r=S.get('https://api.antares.noirlab.edu/v1/loci',params={'elasticsearch_query[locus_listing]':json.dumps(es),'page[limit]':50},timeout=120)
        out=[]
        for x in r.json().get('data',[]):
            a=x['attributes']; p=a['properties']
            out.append({'id':x['id'],'ra':a['ra'],'dec':a['dec'],'survey':p.get('survey'),'num_alerts':p.get('num_alerts'),
                        't_old':p.get('oldest_alert_observation_time'),'t_new':p.get('newest_alert_observation_time'),'ztf':p.get('ztf_object_id')})
        return out
    except Exception as e: return None
rows=[]; raw={}
uniq=L.drop_duplicates(['patch','star_id','ra','dec'])
for i,(_,s) in enumerate(uniq.iterrows()):
    ra,dec=float(s.ra),float(s.dec)
    f=fink(ra,dec); a=alerce(ra,dec); an=antares(ra,dec)
    an_lsst=[x for x in (an or []) if (str(x.get('survey') or '').lower().find('lsst')>=0 or (x.get('ztf') is None and x['id'].startswith('ANT2026')))]
    an_ztf=[x for x in (an or []) if x.get('ztf')]
    srcs=[]
    oids=set([x['r:diaObjectId'] for x in (f or [])]+[x['oid'] for x in (a or [])])
    for o in oids:
        try: srcs+=fink_sources(o)
        except Exception: pass
    raw[f"{s.patch}|{s.star_id}|{ra:.5f}|{dec:.5f}"]={'fink':f,'alerce':a,'antares':an,'sources':srcs}
    print(i,s.patch,s.star_id,s.label4,'fink',None if f is None else len(f),'alerce',None if a is None else len(a),'antares_lsst',len(an_lsst),'antares_ztf',len(an_ztf),'srcs',len(srcs),flush=True)
json.dump(raw,open(f'{BASE}/rubin/rubin_raw.json','w'),default=str)
