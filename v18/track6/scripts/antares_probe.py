import requests, json
def q(ra0,ra1,de0,de1,size=5):
    es={"query":{"bool":{"filter":[{"range":{"ra":{"gte":ra0,"lte":ra1}}},{"range":{"dec":{"gte":de0,"lte":de1}}}]}}}
    r=requests.get('https://api.antares.noirlab.edu/v1/loci',params={'elasticsearch_query[locus_listing]':json.dumps(es),'page[limit]':size},timeout=120)
    return r.status_code, r.json()
for name,box in {'M4':(245.75,246.05,-26.65,-26.40),'Ophiuchus':(257.85,258.15,-24.12,-23.88),'Baades':(270.75,271.06,-30.15,-29.92),'LMC_Bar_E':(83.1,83.9,-70.03,-69.77),'TRAPPIST':(346.48,346.78,-5.17,-4.92)}.items():
    c,j=q(*box)
    d=j.get('data',[]); print(name,c,j.get('meta',{}), len(d))
    for x in d[:5]:
        p=x['attributes']['properties']; a=x['attributes']
        print('   ',a.get('ra'),a.get('dec'),{k:v for k,v in p.items() if 'lsst' in k.lower() or k in('survey','num_alerts','newest_alert_observation_time','ztf_object_id')}, a.get('tags'))
