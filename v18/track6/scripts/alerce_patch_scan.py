import pyvo, json, glob, time
s=pyvo.dal.TAPService('https://tap.alerce.online/tap')
BASE='C:/Users/User/spherex-ml'; res={}
for d in sorted(glob.glob(f'{BASE}/v16/sandbox_v16/mlsandbox/fullcache/*/rows.json')):
    j=json.load(open(d)); p=j['target']
    if j['dec']>35: continue
    q=f"""SELECT sid, COUNT(*) AS n, MIN(firstmjd) AS t0, MAX(lastmjd) AS t1 FROM alerce_tap.object
      WHERE 1=CONTAINS(POINT('ICRS',meanra,meandec),CIRCLE('ICRS',{j['ra']},{j['dec']},0.15)) GROUP BY sid"""
    t=time.time()
    try: tb=s.run_sync(q,timeout=300).to_table(); r=[dict(zip(tb.colnames,[x.item() if hasattr(x,'item') else x for x in row])) for row in tb]
    except Exception as e: r=str(e)[:200]
    print(p,r,round(time.time()-t,1),flush=True); res[p]=r
json.dump(res,open(f'{BASE}/v18/track6/rubin/alerce_patch_scan.json','w'),default=str)
