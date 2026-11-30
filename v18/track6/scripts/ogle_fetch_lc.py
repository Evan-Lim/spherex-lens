"""Fetch OGLE I-band light curves ONLY for OGLE stars inside SPHEREx patches (priority list). Saves track6/ogle/lc/<ident>__<src>.dat"""
import os, sys, time, requests, pandas as pd, numpy as np
from concurrent.futures import ThreadPoolExecutor
T6 = 'C:/Users/User/spherex-ml/v18/track6'
OUT = f'{T6}/ogle/lc'; os.makedirs(OUT, exist_ok=True)
B4 = 'https://www.astrouw.edu.pl/ogle/ogle4/OCVS/'
B3 = 'https://www.astrouw.edu.pl/ogle/ogle3/OIII-CVS/'
S = pd.read_csv(f'{T6}/ogle/ogle_in_patches_stars.csv', low_memory=False).drop_duplicates('ident')
mode = sys.argv[1] if len(sys.argv) > 1 else 'priority'
if mode == 'priority':
    pri = (S.ogle_type.isin(['Mira', 'SRV']) | S.catalog.isin(['cep', 't2cep', 'acep'])
           | ((S.I_mean < 17.5) & S.catalog.isin(['rrlyr', 'ecl', 'dsct'])))
    S = S[pri]
elif mode == 'rest':
    S = S[S.ogle_type != 'OSARG']


def urls(r):
    i, sv, f, c = r.ident, r.survey, r.field, r.catalog
    if sv == 'ogle3':
        return [('o3', f'{B3}{f}/{c}/phot/I/{i}.dat')]
    if c in ('lpv', 'dsct') and f == 'blg':
        return [('o4', f'{B4}{f}/{c}/phot_ogle4/I/{i}.dat'), ('o3', f'{B4}{f}/{c}/phot_ogle3/I/{i}.dat')]
    if c == 'ecl' and f == 'blg':
        return [('o4', f'{B4}{f}/{c}/phot_ogle4/I/{i}.dat')]
    return [('o4', f'{B4}{f}/{c}/phot/I/{i}.dat')]


sess = requests.Session(); sess.headers['User-Agent'] = 'research-script'


def get(job):
    ident, src, url = job
    p = f'{OUT}/{ident}__{src}.dat'
    if os.path.exists(p):
        return ident, src, 'cached'
    for k in range(4):
        try:
            r = sess.get(url, timeout=120)
            if r.status_code == 404:
                return ident, src, '404'
            r.raise_for_status()
            open(p, 'wb').write(r.content)
            return ident, src, len(r.content)
        except Exception as e:
            time.sleep(10 * (k + 1))
    return ident, src, 'fail'


jobs = [(r.ident, s, u) for r in S.itertuples() for s, u in urls(r)]
print('jobs', len(jobs), flush=True)
with ThreadPoolExecutor(2) as ex:
    for n, res in enumerate(ex.map(get, jobs)):
        if n % 25 == 0 or res[2] in ('404', 'fail'):
            print(n, res, flush=True)
print('DONE', flush=True)
