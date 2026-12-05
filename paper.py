"""Finding the ruled lines in a photo of an empty notebook page.

Used by add_paper.py (built-in paper photos), by handwriting.py (writing on a photo) and by app.py
(photos people upload). Lines are found inside a box, so an open notebook can be written on one page
at a time: each page's lines are measured on their own.
"""
import io
import numpy as np
from PIL import Image, ImageOps, ImageFilter

Image.MAX_IMAGE_PIXELS = 60_000_000      # refuse absurd uploads instead of decoding them
LONG_SIDE = 2400                          # uploads are scaled so their longer side is at most this


def line_strength(gray):
    """Positive where a thin dark horizontal line is (dark against the paper just above and below)."""
    g = gray.astype(np.float32)
    bg = np.asarray(Image.fromarray(gray).filter(ImageFilter.BoxBlur(9)), np.float32)
    return np.clip(bg - g, 0, None)


def _peaks(p, thr):
    idx = np.where((p[1:-1] > p[:-2]) & (p[1:-1] >= p[2:]) & (p[1:-1] > thr))[0] + 1
    out = []
    for i in idx:                                   # sub-pixel, from a parabola through the peak
        a, b, c = p[i - 1], p[i], p[i + 1]
        den = a - 2 * b + c
        out.append(i + (0.5 * (a - c) / den if den != 0 else 0))
    return np.array(out)


def detect_rules(gray, box=None):
    """Find the ruled lines inside box (x0, y0, x1, y1 in pixels; default the whole image).

    Returns (rules, x_start, x_end, gap): each rule is (coefficients, ox, oy), meaning y = polyval(c, x - ox) + oy
    in image pixels; x_start/x_end are where the lines begin and end. rules is empty when none were found."""
    H0, W0 = gray.shape
    bx0, by0, bx1, by1 = box or (0, 0, W0, H0)
    bx0, by0 = max(0, int(bx0)), max(0, int(by0))
    bx1, by1 = min(W0, int(bx1)), min(H0, int(by1))
    g = gray[by0:by1, bx0:bx1]
    H, W = g.shape
    if W < 120 or H < 120:
        return [], 0, 0, 0
    s = line_strength(g)
    strip = max(30, min(60, W // 12))
    xs = np.arange(strip // 2, W - strip // 2, strip // 2)
    profiles = {}
    for x in xs:
        p = s[:, x - strip // 2:x + strip // 2].mean(axis=1)
        profiles[x] = np.convolve(p, np.ones(3) / 3, mode="same")

    # line spacing: autocorrelation summed over every column (paper grain and shadows average out); the first
    # strong peak is the spacing itself, later ones are its multiples
    hi = int(max(16, min(200, H // 3)))
    ac = np.zeros(hi + 1)
    for x in xs:
        p = profiles[x] - np.convolve(profiles[x], np.ones(31) / 31, mode="same")    # keep only thin features
        full = np.correlate(p, p, mode="full")[len(p) - 1:len(p) + hi]
        ac += full / max(full[0], 1e-6)
    lo = 8
    cand = [i for i in range(lo + 1, hi) if ac[i] >= ac[i - 1] and ac[i] >= ac[i + 1] and ac[i] > 0]
    if not cand:
        return [], 0, 0, 0
    top = max(ac[i] for i in cand)
    gap = next(i for i in cand if ac[i] >= 0.6 * top)

    # reference column: the one whose peaks are most regular
    best = None
    for x in xs:
        pk = _peaks(profiles[x], np.percentile(profiles[x], 90) * 0.5)
        if len(pk) < 3:
            continue
        good = int(np.sum(np.abs(np.diff(pk) - gap) < gap * 0.15))
        if best is None or good > best[0]:
            best = (good, x, pk)
    if best is None or best[0] < 2:
        return [], 0, 0, gap
    _, x0, seeds = best

    # follow every line sideways from the reference column
    tracks = []
    for y in seeds:
        pts = {x0: y}
        for direction in (1, -1):
            cur, miss = y, 0
            order = xs[xs > x0] if direction == 1 else xs[xs < x0][::-1]
            for x in order:
                pr = profiles[x]
                a, b = int(cur - gap * 0.25), int(cur + gap * 0.25) + 1
                if a < 1 or b >= H - 1:
                    break
                i = int(np.argmax(pr[a:b])) + a
                contrast = pr[i] - np.median(pr[max(0, i - gap):i + gap])
                if contrast > 0.8:
                    cur, pts[x], miss = i, i, 0
                else:
                    miss += 1
                    if miss > 3:
                        break
        tracks.append(pts)
    rules = []
    for pts in tracks:
        if len(pts) < max(4, len(xs) * 0.4):
            continue
        X = np.array(sorted(pts)); Y = np.array([pts[x] for x in X], np.float32)
        c = np.polyfit(X, Y, 2)
        keep = np.abs(np.polyval(c, X) - Y) < 3
        if keep.sum() >= 4:
            c = np.polyfit(X[keep], Y[keep], 2)
        rules.append(dict(c=c, x0=X.min(), x1=X.max()))
    if not rules:
        return [], 0, 0, gap
    rules.sort(key=lambda r: np.polyval(r["c"], W / 2))
    clean = []
    for r in rules:                                   # drop duplicates
        if clean and abs(np.polyval(r["c"], W / 2) - np.polyval(clean[-1]["c"], W / 2)) < gap * 0.5:
            continue
        clean.append(r)
    # keep the longest run with regular spacing
    ys = np.array([np.polyval(r["c"], W / 2) for r in clean])
    if len(ys) >= 3:
        d = np.diff(ys)
        ok = np.abs(d - np.median(d)) < np.median(d) * 0.25
        runs, start = [], 0
        for i, v in enumerate(list(ok) + [False]):
            if not v:
                runs.append((start, i)); start = i + 1
        a, b = max(runs, key=lambda r: r[1] - r[0])
        clean = clean[a:b + 1]
    x_start = float(np.median([r["x0"] for r in clean])) + bx0
    x_end = float(np.median([r["x1"] for r in clean])) + bx0
    return [(r["c"], bx0, by0) for r in clean], x_start, x_end, gap


def _basis(xn, kn, dx, dk):
    return np.stack([xn ** i * kn ** j for i in range(dx + 1) for j in range(dk + 1)], axis=-1)


def smooth_rules(ys, x_start, x_end):
    """Check the ruled lines against each other. ys is (K, W): every line's y at every column.

    One smooth surface y(x, k) is fitted through all the lines (perspective and a gently curled page are smooth),
    and a line that strays from it by more than a fifth of the spacing anywhere along the writing (a line followed
    onto a shadow edge, or bent by its fit past where it was seen) is replaced by the surface. Returns
    (ys, gaps): the checked lines, and gaps (K, W), the smooth line spacing at every line and column. The writing
    takes its letter size from gaps, so one tight or wide gap between two lines does not squash the letters."""
    K, W = ys.shape
    if K < 2:
        return ys, np.full_like(ys, 40.0)
    a, b = max(0.0, float(x_start)), min(W - 1.0, float(x_end))
    xs = np.linspace(a, b, 25).astype(int)
    dk = min(3, K - 2) if K >= 4 else 1
    xn = lambda x: (np.asarray(x, np.float64) - W / 2) / W
    kn = lambda k: (np.asarray(k, np.float64) - K / 2) / K
    XN, KN = np.meshgrid(xn(xs), kn(np.arange(K)))
    A = _basis(XN, KN, 2, dk)                                   # (K, n, terms)
    Y = ys[:, xs].astype(np.float64)
    gap = float(np.median(np.diff(Y, axis=0)))
    good = np.ones(K, bool)
    for _ in range(5):
        c, *_ = np.linalg.lstsq(A[good].reshape(-1, A.shape[-1]), Y[good].ravel(), rcond=None)
        err = np.abs(A @ c - Y).max(axis=1)
        new = err < max(3.0, 0.2 * gap)
        if new.sum() < max(3, A.shape[-1] // K + 2) or (new == good).all():
            break
        good = new
    allx = xn(np.arange(W))
    model = lambda k: _basis(allx, np.full(W, kn(k)), 2, dk) @ c
    out = ys.astype(np.float32).copy()
    for k in np.where(~good)[0]:
        out[k] = model(k)
    gaps = np.array([model(k + 0.5) - model(k - 0.5) for k in range(K)], np.float32)
    return out, np.maximum(gaps, 4.0)


def rules_over(rules, width):
    """(K, width) array: every rule's y at every image column."""
    xs = np.arange(width, dtype=np.float32)
    return np.array([np.polyval(c, xs - ox) + oy for c, ox, oy in rules], np.float32)


def guess_rotation(img):
    """Turn so that the lines run across: compare horizontal and vertical line energy."""
    g = np.asarray(img.convert("L").resize((max(1, img.width // 4), max(1, img.height // 4))), np.float32)
    return "none" if np.abs(np.diff(g, axis=0)).mean() >= np.abs(np.diff(g, axis=1)).mean() else "ccw"


def turn(img, rot):
    return {"none": img, "cw": img.transpose(Image.ROTATE_270), "ccw": img.transpose(Image.ROTATE_90),
            "180": img.transpose(Image.ROTATE_180)}[rot]


def prepare_upload(data, rotate="auto"):
    """Bytes of an uploaded photo -> upright RGB image, longer side at most LONG_SIDE, plus the rotation used."""
    img = ImageOps.exif_transpose(Image.open(io.BytesIO(data))).convert("RGB")
    rot = guess_rotation(img) if rotate == "auto" else rotate
    img = turn(img, rot)
    k = LONG_SIDE / max(img.size)
    if k < 1:
        img = img.resize((round(img.width * k), round(img.height * k)), Image.LANCZOS)
    return img, rot
