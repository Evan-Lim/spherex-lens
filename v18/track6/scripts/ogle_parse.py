"""Parse downloaded OGLE OCVS ident + parameter tables into one unified catalogue (track6/ogle/ogle_catalogue.parquet/csv)."""
import os, re, glob, numpy as np, pandas as pd
RAW='C:/Users/User/spherex-ml/v18/track6/ogle/raw'
COORD=re.compile(r'(\d\d):(\d\d):(\d\d\.\d+)\s+([+-])(\d\d):(\d\d):(\d\d\.\d)')
def f(x):
    try: return float(x)
    except: return np.nan
def parse_ident(path):
    rows=[]
    for line in open(path,errors='replace'):
        m=COORD.search(line)
        if not m: continue
        toks=line[:m.start()].split()
        ident=toks[0]; sub=' '.join(toks[1:])
        h,mi,s,sg,d,dm,ds=m.groups()
        ra=15*(int(h)+int(mi)/60+float(s)/3600); dec=(int(d)+int(dm)/60+float(ds)/3600)*(-1 if sg=='-' else 1)
        rest=line[m.end():].split()
        rows.append((ident,sub,ra,dec,' '.join(rest)))
    return pd.DataFrame(rows,columns=['ident','ident_sub','ra','dec','xids'])
def parse_params(path,kind):
    rows=[]
    for line in open(path,errors='replace'):
        t=line.split()
        if not t or not t[0].startswith('OGLE'): continue
        v=[f(x) for x in t[1:]]+[np.nan]*30
        if kind=='puls':   # I V P dP T0 A R21 phi21 R31 phi31 ...
            d=dict(I_mean=v[0],V_mean=v[1],period=v[2],period_err=v[3],epoch=v[4],I_amp=v[5])
        elif kind=='ecl':  # Imax Vmax P T0 depth1 depth2
            d=dict(I_mean=v[0],V_mean=v[1],period=v[2],period_err=np.nan,epoch=v[3],I_amp=np.nanmax([v[4],v[5]]) if not (np.isnan(v[4]) and np.isnan(v[5])) else np.nan,depth1=v[4],depth2=v[5])
        elif kind=='lpv':  # I V P1 A1 P2 A2 P3 A3
            d=dict(I_mean=v[0],V_mean=v[1],period=v[2],period_err=np.nan,epoch=np.nan,I_amp=v[3],P2=v[4],A2=v[5],P3=v[6],A3=v[7])
        d['ident']=t[0]; rows.append(d)
    return pd.DataFrame(rows)
def kind_of(cat,fn):
    if cat=='lpv': return 'lpv'
    if cat=='ecl': return 'ecl'
    return 'puls'
out=[]
for d in sorted(glob.glob(f'{RAW}/*/*/*')):
    sv,fld,cat=os.path.normpath(d).split(os.sep)[-3:]
    if not os.path.exists(f'{d}/ident.dat'): continue
    idt=parse_ident(f'{d}/ident.dat')
    pars=[]
    for p in sorted(glob.glob(f'{d}/*.dat')):
        fn=os.path.basename(p)
        if fn in ('ident.dat','gc.dat','dsctspecconf.dat'): continue
        df=parse_params(p,kind_of(cat,fn)); df['param_file']=fn; pars.append(df)
    P=pd.concat(pars,ignore_index=True) if pars else pd.DataFrame(columns=['ident'])
    P=P.drop_duplicates('ident',keep='first')
    m=idt.merge(P,on='ident',how='left')
    m['survey']=sv; m['field']=fld; m['catalog']=cat
    out.append(m); print(sv,fld,cat,len(idt),'with params',m.period.notna().sum(),flush=True)
C=pd.concat(out,ignore_index=True)
# normalise epoch to HJD-2450000
C.loc[C.epoch>2400000,'epoch']-=2450000
# OGLE type code
def otype(r):
    cat,sub,pf=r.catalog,str(r.ident_sub),str(r.param_file)
    if cat=='lpv':
        for k in ('Mira','SRV','OSARG'):
            if k in sub.split(): return k
        return pf.replace('s.dat','').replace('.dat','')
    if cat=='ecl': return 'ELL' if 'ELL' in r.ident else ('ECL-'+sub.split()[0] if sub else 'ECL')
    if cat=='rrlyr': return sub.split()[0] if sub else 'RRL'
    if cat=='cep': return 'DCEP_'+sub.split()[0] if sub else 'DCEP'
    if cat=='acep': return 'ACEP_'+sub.split()[0] if sub else 'ACEP'
    if cat=='t2cep': return sub.split()[0] if sub else 'T2CEP'
    if cat=='dsct': return 'DSCT_'+sub.split()[0] if sub else 'DSCT'
    return cat
C['ogle_type']=C.apply(otype,axis=1)
C['chem']=np.where(C.catalog.eq('lpv')&C.ident_sub.astype(str).str.contains(r'C'),'C',np.where(C.catalog.eq('lpv')&C.ident_sub.astype(str).str.contains(r'O'),'O',''))
C.to_csv('C:/Users/User/spherex-ml/v18/track6/ogle/ogle_catalogue.csv.gz',index=False)
print(len(C)); print(C.groupby(['survey','field','catalog']).size())
