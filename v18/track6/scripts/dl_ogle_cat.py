import re, os, requests, sys, time
OUT='C:/Users/User/spherex-ml/v18/track6/ogle/raw'
base={'ogle4':'https://www.astrouw.edu.pl/ogle/ogle4/OCVS/','ogle3':'https://www.astrouw.edu.pl/ogle/ogle3/OIII-CVS/'}
W={'A':['ogle4/blg/lpv','ogle4/blg/rrlyr','ogle4/blg/cep','ogle4/blg/t2cep','ogle4/blg/dsct','ogle4/lmc/acep','ogle4/lmc/cep','ogle4/lmc/dsct','ogle4/lmc/rrlyr','ogle4/lmc/t2cep','ogle4/lmc/ecl',
        'ogle4/smc/acep','ogle4/smc/cep','ogle4/smc/dsct','ogle4/smc/rrlyr','ogle4/smc/t2cep','ogle4/smc/ecl','ogle4/gal/acep'],
   'B':['ogle3/lmc/lpv','ogle3/smc/lpv','ogle3/blg/lpv','ogle4/blg/ecl']}
S=requests.Session(); S.headers['User-Agent']='research-script'
for k in W[sys.argv[1]]:
    sv,fld,t=k.split('/')
    url=f'{base[sv]}{fld}/{t}/'
    for k in range(6):
        try: html=S.get(url,timeout=120).text; break
        except Exception as e: print("retry dir",e,flush=True); time.sleep(20)
    files=[f for f in re.findall(r'href="([^"?/][^"]*)"',html) if (f.endswith('.dat') or f in ('README','remarks.txt'))]
    files.sort(key=lambda f:(f!='README', f!='ident.dat', f=='remarks.txt'))
    od=f'{OUT}/{sv}/{fld}/{t}'; os.makedirs(od,exist_ok=True)
    for f in files:
        p=f'{od}/{f}'
        if os.path.exists(p) and os.path.getsize(p)>0: continue
        for k in range(6):
            try:
                r=S.get(url+f,timeout=3600); r.raise_for_status(); break
            except Exception as e:
                print("retry",f,e,flush=True); time.sleep(20)
        open(p+".part","wb").write(r.content); os.replace(p+".part",p)
        print(sv,fld,t,f,len(r.content),flush=True)
print('DONE',sys.argv[1],flush=True)
