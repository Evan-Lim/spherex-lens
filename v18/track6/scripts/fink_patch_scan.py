import json, glob, os, requests, time, sys
BASE='C:/Users/User/spherex-ml'
out={}
S=requests.Session()
for d in sorted(glob.glob(f'{BASE}/v16/sandbox_v16/mlsandbox/fullcache/*/rows.json')):
    j=json.load(open(d)); p=j['target']
    t=time.time()
    try:
        r=S.post('https://api.lsst.fink-portal.org/api/v1/conesearch',json={'ra':j['ra'],'dec':j['dec'],'radius':600,'kind':'across','n':100,
            'columns':'r:diaObjectId,r:ra,r:dec,r:midpointMjdTai,r:band,r:psfFlux,r:scienceFlux'},timeout=300)
        res=r.json() if r.status_code==200 else {'http':r.status_code}
    except Exception as e: res={'err':str(e)}
    n=len(res) if isinstance(res,list) else res
    print(p,j['ra'],j['dec'],n,round(time.time()-t,1),flush=True)
    out[p]={'ra':j['ra'],'dec':j['dec'],'result':res}
json.dump(out,open(f'{BASE}/v18/track6/rubin/fink_patch_scan.json','w'))
