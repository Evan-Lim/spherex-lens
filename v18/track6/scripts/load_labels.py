import numpy as np, json, glob, os, pandas as pd
BASE='C:/Users/User/spherex-ml'
def visits(patch):
    j=json.load(open(f'{BASE}/v16/sandbox_v16/mlsandbox/fullcache/{patch}/rows.json'))
    t=np.sort(np.unique([r['t_min'] for r in j['rows']]))
    groups=[]; cur=[t[0]]
    for x in t[1:]:
        if x-cur[-1]>20: groups.append(cur); cur=[x]
        else: cur.append(x)
    groups.append(cur)
    return j['ra'],j['dec'],t,[(g[0],g[-1],float(np.mean(g)),len(g)) for g in groups]
def labels():
    out=[]
    for f in sorted(glob.glob(f'{BASE}/v17/track2/realexam7/*.npz')):
        p=os.path.basename(f)[:-4]; d=np.load(f,allow_pickle=True)
        df=pd.DataFrame({k:d[k] for k in ['ra','dec','label4','star_id','gmag','vtype','vamp','fc_A','fc_B','pair','n_visits','provenance','sep_arcsec','sig','sig_B']})
        df['patch']=p; df['row']=np.arange(len(df)); out.append(df)
    return pd.concat(out,ignore_index=True)
if __name__=='__main__':
    L=labels()
    print(L.label4.value_counts())
    print(pd.crosstab(L.patch,L.label4))
    c=L[L.label4=='changed_real']; print(c[['patch','ra','dec','star_id','gmag','vtype','vamp','pair','fc_A','fc_B']].to_string())
    for p in sorted(L.patch.unique()):
        ra,dec,t,v=visits(p); print(p,ra,dec,len(t),[(round(a,1),round(b,1),n) for a,b,m,n in v])
