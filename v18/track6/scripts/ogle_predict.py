"""Build track6/ogle_in_patches.csv: OGLE OCVS stars inside SPHEREx patches with predicted phase and I mag at every SPHEREx visit.
Model: if a Fourier fit from the star's own OGLE light curve exists (track6/ogle/lcfits.json) it is used; otherwise a catalogue-only
model (pulsator: sinusoid with full amplitude A, max at epoch; eclipsing: Gaussian eclipses of the catalogue depths; LPV without
epoch: no phase)."""
import json, glob, os, numpy as np, pandas as pd
from astropy.time import Time
from astropy.coordinates import SkyCoord, EarthLocation
import astropy.units as u

BASE = 'C:/Users/User/spherex-ml'
T6 = f'{BASE}/v18/track6'
C = pd.read_csv(f'{T6}/ogle/ogle_catalogue.csv.gz', low_memory=False)
toks = C.ident_sub.astype(str).str.split()
is_lpv = C.catalog.eq('lpv')
C['chem'] = np.where(is_lpv & toks.apply(lambda t: 'C' in t), 'C', np.where(is_lpv & toks.apply(lambda t: 'O' in t), 'O', ''))
# merge duplicate LPV entries (OGLE-III blg LPV vs OGLE-IV blg Miras share IDs): keep OGLE-IV row, carry OGLE-III extras
d3 = C[(C.survey == 'ogle3') & (C.catalog == 'lpv')].drop_duplicates('ident').set_index('ident')
dup = C.duplicated('ident', keep=False)
o4 = C[dup & (C.survey == 'ogle4')].copy()
for c in ['P2', 'A2', 'P3', 'A3', 'chem']:
    o4[c] = o4.ident.map(d3[c])
o4['also_in'] = 'ogle3'
C = pd.concat([C[~dup], o4], ignore_index=True)
TM = pd.read_csv(f'{T6}/type_map.csv')
tm = dict(zip(TM[TM.source == 'OGLE'].code, TM[TM.source == 'OGLE'].unified_class))


def uclass(t):
    t = str(t)
    if t in tm:
        return tm[t]
    if t.startswith('ECL'):
        return 'eclipsing'
    if t.startswith(('DCEP', 'ACEP')) or t == '1O':
        return 'pulsator'
    return 'other'


C['unified_class'] = C.ogle_type.map(uclass)
fits = json.load(open(f'{T6}/ogle/lcfits.json')) if os.path.exists(f'{T6}/ogle/lcfits.json') else {}
geo = EarthLocation.from_geocentric(0, 0, 0, unit=u.m)


def groups(t, gap):
    g, cur = [], [t[0]]
    for x in t[1:]:
        if x - cur[-1] > gap:
            g.append(np.array(cur)); cur = [x]
        else:
            cur.append(x)
    g.append(np.array(cur))
    return g


def model_mag(r, hjd):
    """returns (phase, I_pred, sigma_phase, model_name)"""
    f = fits.get(r.ident)
    if f and f.get('ok'):
        P, T0 = f['P'], f['T0']
        ph = ((hjd - T0) / P) % 1.0
        a, b = np.array(f['a']), np.array(f['b'])
        k = np.arange(1, len(a) + 1)
        m = f['m0'] + np.sum(a[:, None] * np.cos(2 * np.pi * k[:, None] * ph[None, :]) + b[:, None] * np.sin(2 * np.pi * k[:, None] * ph[None, :]), axis=0)
        for e in f.get('extra', []):
            ph2 = ((hjd - T0) / e['P']) % 1.0
            m = m + e['a'] * np.cos(2 * np.pi * ph2) + e['b'] * np.sin(2 * np.pi * ph2)
        sig = np.abs(hjd - f['tref']) * f.get('sigP', 0) / P ** 2 + f.get('jitter_phase', 0)
        return ph, m, np.minimum(sig, 0.5), f['model']
    P, T0, A = r.period, r.epoch, r.I_amp
    if not np.isfinite(P) or not np.isfinite(T0):
        nan = np.full_like(hjd, np.nan)
        return nan, nan, nan, 'none(no epoch; LPV catalogue has no T0)'
    ph = ((hjd - T0) / P) % 1.0
    dP = r.period_err if np.isfinite(r.period_err) else 1e-5 * P
    sig = np.minimum(np.abs(hjd - T0) * dP / P ** 2, 0.5)
    if r.catalog == 'ecl':
        w = 0.03
        d1 = r.depth1 if np.isfinite(r.depth1) else 0.0
        d2 = r.depth2 if np.isfinite(r.depth2) else 0.0
        dph = lambda x: (x + 0.5) % 1.0 - 0.5
        m = r.I_mean + d1 * np.exp(-0.5 * (dph(ph) / w) ** 2) + d2 * np.exp(-0.5 * (dph(ph - 0.5) / w) ** 2)
        return ph, m, sig, 'catalog_gauss_eclipse(I_mean=max light)'
    A = A if np.isfinite(A) else 0.0
    return ph, r.I_mean - 0.5 * A * np.cos(2 * np.pi * ph), sig, 'catalog_sinusoid'


def safe(f, x):
    x = x[np.isfinite(x)]
    return float(f(x)) if len(x) else np.nan


rows, epochs, sel = [], [], []
for d in sorted(glob.glob(f'{BASE}/v16/sandbox_v16/mlsandbox/fullcache/*/rows.json')):
    j = json.load(open(d)); p = j['target']; ra0, de0 = j['ra'], j['dec']
    cosd = np.cos(np.radians(de0))
    dx = ((C.ra - ra0 + 180) % 360 - 180) * cosd
    dy = C.dec - de0
    rr = np.hypot(dx, dy)
    m = rr < 0.125
    if not m.any():
        continue
    S = C[m].copy(); S['patch'] = p; S['dx_deg'] = dx[m]; S['dy_deg'] = dy[m]; S['r_deg'] = rr[m]
    S['in_square'] = (np.abs(dx[m]) <= 0.08) & (np.abs(dy[m]) <= 0.08)
    sel.append(S)
    t = np.sort(np.unique([x['t_min'] for x in j['rows']]))
    tt = Time(t, format='mjd', scale='utc')
    ltt = tt.light_travel_time(SkyCoord(ra0 * u.deg, de0 * u.deg), kind='heliocentric', location=geo)
    hjd = (tt.utc.jd + ltt.to_value(u.day)) - 2450000.0
    V = groups(t, 20.0); E = groups(t, 1.0)
    for _, s in S.iterrows():
        ph, mag, sig, mod = model_mag(s, hjd)
        for vi, g in enumerate(V):
            idx = np.searchsorted(t, g)
            gm = g.mean()
            ph_m, mag_m, sig_m, _ = model_mag(s, np.array([np.interp(gm, t, hjd)]))
            rows.append(dict(patch=p, ident=s.ident, visit=vi, t_start_mjd=g[0], t_end_mjd=g[-1], t_mean_mjd=gm, n_exp=len(g),
                             phase_at_mean=ph_m[0], phase_sigma=sig_m[0], I_pred_at_mean=mag_m[0],
                             I_pred_median=safe(np.median, mag[idx]), I_pred_min=safe(np.min, mag[idx]), I_pred_max=safe(np.max, mag[idx]),
                             model=mod))
        for ei, g in enumerate(E):
            idx = np.searchsorted(t, g)
            vi = [k for k, G in enumerate(V) if G[0] <= g[0] <= G[-1]][0]
            epochs.append(dict(patch=p, ident=s.ident, visit=vi, epoch_idx=ei, t_mean_mjd=g.mean(), n_exp=len(g),
                               phase=safe(np.median, ph[idx]), I_pred=safe(np.median, mag[idx]),
                               I_pred_min=safe(np.min, mag[idx]), I_pred_max=safe(np.max, mag[idx])))
S = pd.concat(sel, ignore_index=True); R = pd.DataFrame(rows); Ep = pd.DataFrame(epochs)
keep = ['patch', 'ident', 'survey', 'field', 'catalog', 'ogle_type', 'unified_class', 'chem', 'ra', 'dec', 'r_deg', 'in_square',
        'I_mean', 'V_mean', 'period', 'period_err', 'epoch', 'I_amp', 'depth1', 'depth2', 'P2', 'A2', 'P3', 'A3', 'xids']
out = R.merge(S[keep], on=['patch', 'ident'], how='left').rename(columns={'epoch': 'epoch_hjd_minus_2450000'})
cols = ['patch', 'ident', 'visit', 't_start_mjd', 't_end_mjd', 't_mean_mjd', 'n_exp', 'phase_at_mean', 'phase_sigma', 'I_pred_at_mean',
        'I_pred_median', 'I_pred_min', 'I_pred_max', 'model'] + [c if c != 'epoch' else 'epoch_hjd_minus_2450000' for c in keep[2:]]
out = out[cols]
out['reliability'] = np.select([out.phase_sigma.isna(), out.phase_sigma < 0.05, out.phase_sigma < 0.15], ['none', 'high', 'medium'], 'low')
out['visit_span_gt40d'] = (out.t_end_mjd - out.t_start_mjd) > 40
out.to_csv(f'{T6}/ogle_in_patches.csv', index=False, float_format='%.6g')
Ep.to_csv(f'{T6}/ogle/ogle_in_patches_epochs.csv.gz', index=False, float_format='%.6g')
S.to_csv(f'{T6}/ogle/ogle_in_patches_stars.csv', index=False, float_format='%.8g')
pr = []
for (p, i), g in out.groupby(['patch', 'ident']):
    g = g.sort_values('visit')
    for a in range(len(g)):
        for b in range(a + 1, len(g)):
            A = g.iloc[a]; B = g.iloc[b]
            pr.append(dict(patch=p, ident=i, pair=f'{int(A.visit)}-{int(B.visit)}', dI_pred=B.I_pred_at_mean - A.I_pred_at_mean,
                           dI_pred_median=B.I_pred_median - A.I_pred_median, unified_class=A.unified_class, ogle_type=A.ogle_type,
                           I_mean=A.I_mean, I_amp=A.I_amp, model=A.model, phase_sigma_max=max(A.phase_sigma, B.phase_sigma), reliability=A.reliability,
                           long_visit=bool(A.visit_span_gt40d or B.visit_span_gt40d)))
PR = pd.DataFrame(pr)
PR.to_csv(f'{T6}/ogle/ogle_pair_predictions.csv', index=False, float_format='%.6g')
print('stars', S.groupby('patch').size().to_dict())
print('rows', len(out), 'epoch rows', len(Ep), 'pairs', len(PR))
print(out.drop_duplicates(['patch', 'ident']).model.value_counts().to_dict())
