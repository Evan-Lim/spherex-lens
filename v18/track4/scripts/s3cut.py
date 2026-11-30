"""Make IRSA-style cut-outs (IMAGE, FLAGS, VARIANCE, WCS-WAVE; no ZODI/EPSF -- same layers as the v16 fullcache files)
from the public SPHEREx S3 bucket with HTTP range requests (one request per image row segment).
The laptop link is ~0.4 MB/s and the IRSA cutout service now returns a 3.9 MB EPSF table per exposure (24 GB total);
this needs ~0.35 MB per exposure.  Header handling mirrors IRSA ibe/cutout: CRPIX1/2, CRPIX1A/2A, CRPIX1W/2W shifted by
the cut-out origin, NAXIS1/2 set."""
import os, threading, time
import numpy as np
import requests
from astropy.io import fits
from astropy.wcs import WCS

S3 = "https://nasa-irsa-spherex.s3.amazonaws.com/"
_loc = threading.local()
WCSLOCK = threading.Lock()
PIX = 6.15 / 3600


def sess():
    if not hasattr(_loc, "s"):
        _loc.s = requests.Session()
        a = requests.adapters.HTTPAdapter(pool_connections=4, pool_maxsize=64)
        _loc.s.mount("https://", a)
    return _loc.s


def rng(url, a, b, tries=8):
    for k in range(tries):
        try:
            r = sess().get(url, headers={"Range": f"bytes={a}-{b}"}, timeout=(10, 20))
            if r.status_code == 206:
                return r.content
            if r.status_code in (403, 404):
                raise FileNotFoundError(f"{r.status_code} {url}")
        except FileNotFoundError:
            raise
        except Exception:
            pass
        time.sleep(1 + 2 * k)
    raise IOError(f"range failed {url} {a}-{b}")


def _hdr(buf, off=0):
    i = off
    while True:
        c = buf[i:i + 80]
        if len(c) < 80:
            return None, None
        if c[:8] == b"END     ":
            break
        i += 80
    n = ((i - off) // 80 + 1) * 80
    n = (n + 2879) // 2880 * 2880
    return fits.Header.fromstring(buf[off:off + n].decode("ascii")), n


def head_at(url, off, guess=34560):
    b = rng(url, off, off + guess - 1)
    h, n = _hdr(b)
    if h is None:
        b = rng(url, off, off + 4 * guess - 1); h, n = _hdr(b)
    return h, n


def datasize(h):
    n = abs(int(h["BITPIX"])) // 8
    for k in range(1, int(h["NAXIS"]) + 1):
        n *= int(h[f"NAXIS{k}"])
    n += int(h.get("PCOUNT", 0))
    return (n + 2879) // 2880 * 2880


_SKIP = {"XTENSION", "BITPIX", "NAXIS", "NAXIS1", "NAXIS2", "PCOUNT", "GCOUNT", "TFIELDS", "THEAP", "ZIMAGE", "ZTENSION",
         "ZBITPIX", "ZNAXIS", "ZNAXIS1", "ZNAXIS2", "ZPCOUNT", "ZGCOUNT", "ZTILE1", "ZTILE2", "ZCMPTYPE", "ZQUANTIZ", "ZDITHER0",
         "ZSIMPLE", "ZEXTEND", "ZBLOCKED", "ZHECKSUM", "ZDATASUM", "CHECKSUM", "DATASUM"}


def image_header(h):
    """uncompressed IMAGE-extension header from a tile-compressed BINTABLE header (keeps all user keywords)."""
    if not h.get("ZIMAGE"):
        return h, int(h["NAXIS1"])
    out = fits.Header()
    for c in h.cards:
        k = c.keyword
        if k in _SKIP or k.startswith(("TTYPE", "TFORM", "TUNIT", "ZNAME", "ZVAL")) or k == "":
            continue
        out.append(c)
    return out, int(h["ZNAXIS1"])


def rows_compressed(url, off, h, y0, y1, x0, x1, pool):
    """RICE_1 tile-compressed image with one tile per row: descriptors -> heap range -> decode rows."""
    assert h["ZCMPTYPE"].strip() == "RICE_1" and int(h["ZTILE2"]) == 1
    rb = int(h["NAXIS1"]); nx = int(h["ZNAXIS1"])
    tf = h["TFORM1"].strip()
    q = "Q" in tf
    d = rng(url, off + y0 * rb, off + (y1 + 1) * rb - 1)
    desc = []
    for i in range(y1 - y0 + 1):
        r = d[i * rb:(i + 1) * rb]
        cnt, po = (np.frombuffer(r[:16], ">i8") if q else np.frombuffer(r[:8], ">i4"))
        desc.append((int(cnt), int(po)))
    theap = int(h.get("THEAP", rb * int(h["NAXIS2"])))
    lo = min(p for c, p in desc); hi = max(p + c for c, p in desc)
    # heap of the needed rows (~7 kB per FLAGS row): fetch in parallel chunks (per-stream throughput is the limit)
    cuts = np.linspace(lo, hi, 9).astype(int)
    parts = [(off + theap + a, off + theap + b - 1) for a, b in zip(cuts[:-1], cuts[1:]) if b > a]
    get = lambda ab: rng(url, *ab)
    heap = b"".join(pool.map(get, parts) if pool is not None else [get(p) for p in parts])
    bp = int(dict((h[f"ZNAME{i}"].strip(), h[f"ZVAL{i}"]) for i in range(1, 3) if f"ZNAME{i}" in h).get("BYTEPIX", 4))
    bs = int(dict((h[f"ZNAME{i}"].strip(), h[f"ZVAL{i}"]) for i in range(1, 3) if f"ZNAME{i}" in h).get("BLOCKSIZE", 32))
    from astropy.io.fits.hdu.compressed._codecs import Rice1
    codec = Rice1(blocksize=bs, bytepix=bp, tilesize=nx)
    dt = {1: np.uint8, 2: np.int16, 4: np.int32}[bp]
    out = np.empty((y1 - y0 + 1, x1 - x0 + 1), dt)
    for i, (c, p) in enumerate(desc):
        row = np.frombuffer(np.asarray(codec.decode(np.frombuffer(heap[p - lo:p - lo + c], np.uint8))).tobytes(), dt)
        out[i] = row[x0:x1 + 1]
    return out


def cutout(access_url, ra, dec, size_deg, out, pool=None):
    url = S3 + access_url.split("/ibe/data/spherex/")[-1]
    b0 = rng(url, 0, 40319)
    h0, n0 = _hdr(b0)
    h1, n1 = _hdr(b0, n0)
    if h1 is None:
        h1, n1 = head_at(url, n0)
    off_img = n0 + n1
    with WCSLOCK:
        W = WCS(h1)
        xc, yc = W.all_world2pix([[ra, dec]], 0, quiet=True)[0]
    half = size_deg / 2 / PIX
    nx, ny = image_header(h1)[1], int(h1.get("ZNAXIS2", h1["NAXIS2"]))
    if h1.get("ZIMAGE"):
        raise ValueError("compressed IMAGE not supported")
    x0, x1 = max(0, int(round(xc - half))), min(nx - 1, int(round(xc + half)))
    y0, y1 = max(0, int(round(yc - half))), min(ny - 1, int(round(yc + half)))
    if x1 - x0 < 20 or y1 - y0 < 20:
        raise ValueError("target off detector")
    # FLAGS / VARIANCE headers
    off_fh = off_img + datasize(h1)
    hf, nf = head_at(url, off_fh)
    off_f = off_fh + nf
    off_vh = off_f + datasize(hf)
    hv, nv = head_at(url, off_vh)
    off_v = off_vh + nv
    # WCS-WAVE: walk the remaining headers (ZODI, EPSF, WCS-WAVE)
    o = off_v + datasize(hv); hw = None; wdata = None
    for _ in range(4):
        h, n = head_at(url, o, 11520)
        if h.get("EXTNAME") == "WCS-WAVE":
            hw = h; wdata = rng(url, o + n, o + n + datasize(h) - 1); break
        o += n + datasize(h)
    rows = list(range(y0, y1 + 1))
    m = len(rows)
    arrs = [None, None, None]
    jobs, plain = [], []
    for k, (base, h) in enumerate(((off_img, h1), (off_f, hf), (off_v, hv))):
        if h.get("ZIMAGE"):
            continue
        bp = abs(int(h["BITPIX"])) // 8; plain.append(k)
        for y in rows:
            a = base + (y * nx + x0) * bp
            jobs.append((a, a + (x1 - x0 + 1) * bp - 1))
    get = lambda ab: rng(url, *ab)
    res = list(pool.map(get, jobs)) if pool is not None else [get(j) for j in jobs]
    for i, k in enumerate(plain):
        h = (h1, hf, hv)[k]
        dt = {-32: ">f4", 32: ">i4", 16: ">i2", -64: ">f8"}[int(h["BITPIX"])]
        arrs[k] = np.frombuffer(b"".join(res[i * m:(i + 1) * m]), dtype=dt).reshape(m, x1 - x0 + 1)
    for k, (base, h) in enumerate(((off_img, h1), (off_f, hf), (off_v, hv))):
        if h.get("ZIMAGE"):
            arrs[k] = rows_compressed(url, base, h, y0, y1, x0, x1, pool)
    hl = fits.HDUList([fits.PrimaryHDU(header=h0)])
    for arr, h in zip(arrs, (h1, hf, hv)):
        h = image_header(h)[0].copy()
        h["NAXIS1"], h["NAXIS2"] = arr.shape[1], arr.shape[0]
        for ax, off in ((1, x0), (2, y0)):
            for key in (f"CRPIX{ax}", f"CRPIX{ax}A", f"CRPIX{ax}W"):
                if key in h:
                    h[key] = h[key] - off
        hl.append(fits.ImageHDU(data=arr, header=h))
    if hw is not None:
        raw = hw.tostring().encode("ascii") + wdata
        hl.append(fits.BinTableHDU.fromstring(raw))
    hl.writeto(out + ".part", overwrite=True, output_verify="silentfix")
    os.replace(out + ".part", out)
    return out, (x0, y0, x1, y1)
