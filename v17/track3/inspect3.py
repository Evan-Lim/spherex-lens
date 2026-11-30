import numpy as np, glob, json, os, sys
for p in sorted(glob.glob(sys.argv[1] if len(sys.argv) > 1 else 'astexam7/*.npz')):
    z = np.load(p); nm = os.path.basename(p)[:-4]; s = json.load(open(f'specs/{nm}.json'))
    t = s['target_ast']
    lab = [(int(a), round(float(b), 1), str(c)[:18], round(float(d), 1), round(float(e), 1), int(k)) for a, b, c, d, e, k in
           zip(z['src'], z['vmag'], z['designation'], z['X'][:, 0], z['ast_sep_arcsec'], z['kind']) if a in (20, 27, 28)]
    print(nm, 'target', t['designation'][:20], 'V', t['v_mag'], 'ast A/B', z['n_ast_in_field'].tolist(), 'hits', lab, 'steady', int((z['src'] == 26).sum()), 'n', len(z['y']))
