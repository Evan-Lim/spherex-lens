s=open("build_patch.py").read()
old='''        ll, x, y = lnlam_at(e, wcs, stars_ra, stars_dec)
        H, W = img.shape'''
new='''        ll, x, y = lnlam_at(e, wcs, stars_ra, stars_dec)
        H, W = img.shape
        try:
            fw = float(fits.getheader(e["path"], "IMAGE").get("PSF_FWHM") or 7.4)
        except Exception:
            fw = 7.4
        psig2 = (fw / 2.3548 / 6.15) ** 2 + 1 / 12          # Gaussian PSF (px^2) + pixel-integration term'''
assert old in s; s=s.replace(old,new)
old='''            bg = np.median(bgp); sbg = 1.4826 * np.median(np.abs(bgp - bg))
            F[s, k] = img[box].sum() - 25 * bg
            E[s, k] = np.sqrt(var[box].sum() + (25 * 1.2533 * sbg) ** 2 / bgp.size)'''
new='''            bg = np.median(bgp); sbg = 1.4826 * np.median(np.abs(bgp - bg))
            # PSF-weighted flux at the exact sub-pixel position (5x5): halves the noise of crowded
            # stars against a plain 5x5 box (phot_test.py: Bulge_East G14-15.5 13 % -> 5 %)
            dyp, dxp = y[s] - Y0, x[s] - X0
            g = np.exp(-((_YY5 - dyp) ** 2 + (_XX5 - dxp) ** 2) / (2 * psig2)); g /= g.sum()
            w2 = (g ** 2).sum()
            F[s, k] = ((img[box] - bg) * g).sum() / w2
            E[s, k] = np.sqrt((g ** 2 * var[box]).sum() + (g.sum() * 1.2533 * sbg) ** 2 / bgp.size) / w2'''
assert old in s; s=s.replace(old,new)
s=s.replace('''# ---------------------------------------------------------------- star photometry on single exposures''','''# ---------------------------------------------------------------- star photometry on single exposures
_YY5, _XX5 = np.mgrid[-2:3, -2:3]''')
open("build_patch.py","w").write(s); print("ok")
