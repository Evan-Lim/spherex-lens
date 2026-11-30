import json, glob, numpy as np, pandas as pd
BASE='C:/Users/User/spherex-ml'
C=pd.read_csv(f'{BASE}/v18/track6/ogle/ogle_catalogue.csv.gz',low_memory=False)
P=[]
for d in sorted(glob.glob(f'{BASE}/v16/sandbox_v16/mlsandbox/fullcache/*/rows.json')):
    j=json.load(open(d)); P.append((j['target'],j['ra'],j['dec']))
sel=[]
for p,ra0,de0 in P:
    dx=(C.ra-ra0)*np.cos(np.radians(de0)); dx=(dx+180*np.cos(np.radians(de0)))%(360*np.cos(np.radians(de0)))-180*np.cos(np.radians(de0))
    dy=C.dec-de0; r=np.hypot(dx,dy)
    m=r<0.125
    if m.sum():
        s=C[m].copy(); s['patch']=p; s['dx_deg']=dx[m]; s['dy_deg']=dy[m]; s['r_deg']=r[m]; s['in_square']=(np.abs(dx[m])<=0.08)&(np.abs(dy[m])<=0.08); sel.append(s)
S=pd.concat(sel,ignore_index=True)
print(pd.crosstab(S.patch,S.survey+'/'+S.catalog))
print(pd.crosstab(S.patch,S.in_square))
S.to_csv(f'{BASE}/v18/track6/ogle/ogle_sel_tmp.csv',index=False)
