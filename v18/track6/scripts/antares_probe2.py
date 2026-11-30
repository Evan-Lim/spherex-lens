import requests, json
for name,box in {'TRAPPIST':(346.48,346.78,-5.17,-4.92),'Ecl_330':(332.0,332.3,-11.6,-11.36),'M4':(245.75,246.05,-26.65,-26.40),'Ophiuchus':(257.85,258.15,-24.12,-23.88)}.items():
    es={"query":{"bool":{"filter":[{"range":{"ra":{"gte":box[0],"lte":box[1]}}},{"range":{"dec":{"gte":box[2],"lte":box[3]}}},{"range":{"properties.newest_alert_observation_time":{"gte":61000}}}]}}}
    r=requests.get('https://api.antares.noirlab.edu/v1/loci',params={'elasticsearch_query[locus_listing]':json.dumps(es),'page[limit]':3},timeout=120); j=r.json()
    print(name,r.status_code,j.get('meta'))
    for x in j.get('data',[])[:2]: print('   ',x['id'],sorted(x['attributes']['properties'].keys())[:40])
