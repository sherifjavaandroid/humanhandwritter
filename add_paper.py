"""Turn a photo of an empty ruled notebook page into a paper background for Handwriting Studio.

    python add_paper.py photo.jpg --name "Spiral notebook, sunny desk"
    python add_paper.py photo.jpg --name "Tabbed notebook" --rotate cw

The photo is turned so the ruled lines run across (--rotate: none, cw, ccw, 180; by default the lines decide,
and the binding is assumed to be on the left after turning), scaled to 1800 px wide, and its ruled lines are found
and measured. The result goes to web/papers/<id>.jpg plus an entry in web/papers/papers.json, which both the local
app and the online page read. Use --debug to also save a picture with the lines that were found drawn on it.
"""
import os, re, sys, json, argparse
import numpy as np
from PIL import Image, ImageOps, ImageDraw, ImageFilter

HERE = os.path.dirname(os.path.abspath(__file__))
PAPER_DIR = os.path.join(HERE, "web", "papers")
OUT_W = 1800


def line_strength(gray):
    """Positive where a thin dark horizontal line is (dark against the paper just above and below)."""
    g = gray.astype(np.float32)
    bg = np.asarray(Image.fromarray(gray).filter(ImageFilter.BoxBlur(9)), np.float32)
    return np.clip(bg - g, 0, None)


def detect_rules(gray):
    """Find the ruled lines. Returns (rules, x_start, x_end): each rule is quadratic coefficients of y(x)."""
    H, W = gray.shape
    s = line_strength(gray)
    strip = 60
    xs = np.arange(strip // 2, W - strip // 2, strip // 2)
    profiles = {}
    for x in xs:
        p = s[:, x - strip // 2:x + strip // 2].mean(axis=1)
        p = np.convolve(p, np.ones(3) / 3, mode="same")
        profiles[x] = p

    def peaks(p, thr):
        idx = np.where((p[1:-1] > p[:-2]) & (p[1:-1] >= p[2:]) & (p[1:-1] > thr))[0] + 1
        # refine to sub-pixel with a parabola
        out = []
        for i in idx:
            a, b, c = p[i - 1], p[i], p[i + 1]
            den = a - 2 * b + c
            out.append(i + (0.5 * (a - c) / den if den != 0 else 0))
        return np.array(out)

    # line spacing from the strongest columns' autocorrelation
    mid = xs[len(xs) // 2]
    p = profiles[mid] - profiles[mid].mean()
    ac = np.correlate(p, p, mode="full")[len(p) - 1:]
    lo = 25
    gap = lo + int(np.argmax(ac[lo:200]))
    # reference column: the one whose peaks are most regular
    best = None
    for x in xs:
        pk = peaks(profiles[x], np.percentile(profiles[x], 90) * 0.5)
        if len(pk) < 5:
            continue
        d = np.diff(pk)
        good = np.sum(np.abs(d - gap) < gap * 0.15)
        if best is None or good > best[0]:
            best = (good, x, pk)
    _, x0, seeds = best
    seeds = [y for y in seeds]
    # keep only the regular run of seeds
    tracks = []
    for y in seeds:
        pts = {x0: y}
        for direction in (1, -1):
            cur, miss = y, 0
            order = xs[xs > x0] if direction == 1 else xs[xs < x0][::-1]
            for x in order:
                pr = profiles[x]
                lo_, hi_ = int(cur - gap * 0.25), int(cur + gap * 0.25) + 1
                if lo_ < 1 or hi_ >= H - 1:
                    break
                seg = pr[lo_:hi_]
                i = int(np.argmax(seg)) + lo_
                local = pr[max(0, i - gap):i + gap]
                contrast = pr[i] - np.median(local)
                if contrast > 0.8:
                    cur = i
                    pts[x] = i
                    miss = 0
                else:
                    miss += 1
                    if miss > 3:
                        break
        tracks.append(pts)
    rules = []
    for pts in tracks:
        if len(pts) < len(xs) * 0.4:
            continue
        X = np.array(sorted(pts)); Y = np.array([pts[x] for x in X], np.float32)
        c = np.polyfit(X, Y, 2)
        res = np.abs(np.polyval(c, X) - Y)
        keep = res < 3
        if keep.sum() >= 6:
            c = np.polyfit(X[keep], Y[keep], 2)
        rules.append(dict(c=c, x0=X.min(), x1=X.max()))
    rules.sort(key=lambda r: np.polyval(r["c"], W / 2))
    # drop duplicates and outliers in spacing
    clean = []
    for r in rules:
        if clean and abs(np.polyval(r["c"], W / 2) - np.polyval(clean[-1]["c"], W / 2)) < gap * 0.5:
            continue
        clean.append(r)
    # longest run with regular spacing
    ys = np.array([np.polyval(r["c"], W / 2) for r in clean])
    d = np.diff(ys)
    ok = np.abs(d - np.median(d)) < np.median(d) * 0.25
    runs, start = [], 0
    for i, v in enumerate(list(ok) + [False]):
        if not v:
            runs.append((start, i)); start = i + 1
    a, b = max(runs, key=lambda r: r[1] - r[0])
    clean = clean[a:b + 1]
    x_start = float(np.median([r["x0"] for r in clean]))
    x_end = float(np.median([r["x1"] for r in clean]))
    return clean, x_start, x_end, gap


def guess_rotation(img):
    """Turn so that the lines run across: compare horizontal and vertical line energy."""
    g = np.asarray(img.convert("L").resize((img.width // 4, img.height // 4)), np.float32)
    gy = np.abs(np.diff(g, axis=0)).mean()
    gx = np.abs(np.diff(g, axis=1)).mean()
    return "none" if gy >= gx else "ccw"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("photo")
    ap.add_argument("--name", required=True, help="name shown in the paper picker")
    ap.add_argument("--id", help="file name to use (default: made from --name)")
    ap.add_argument("--rotate", choices=["auto", "none", "cw", "ccw", "180"], default="auto")
    ap.add_argument("--mirror", action="store_true", help="flip left-right after turning (binding must end up on the left)")
    ap.add_argument("--skip", type=int, default=1, help="ruled lines at the top left empty (default 1)")
    ap.add_argument("--debug", action="store_true")
    a = ap.parse_args()

    img = ImageOps.exif_transpose(Image.open(a.photo)).convert("RGB")
    rot = guess_rotation(img) if a.rotate == "auto" else a.rotate
    img = {"none": img, "cw": img.transpose(Image.ROTATE_270), "ccw": img.transpose(Image.ROTATE_90),
           "180": img.transpose(Image.ROTATE_180)}[rot]
    if a.mirror:
        img = ImageOps.mirror(img)
    img = img.resize((OUT_W, round(img.height * OUT_W / img.width)), Image.LANCZOS)
    W, H = img.size
    gray = np.asarray(img.convert("L"))
    rules, x_start, x_end, gap = detect_rules(gray)
    if len(rules) < 8:
        sys.exit(f"only {len(rules)} ruled lines were found; is the page lit evenly and in focus?")

    pid = a.id or re.sub(r"[^a-z0-9]+", "-", a.name.lower()).strip("-")[:40] or "paper"
    os.makedirs(PAPER_DIR, exist_ok=True)
    img.save(os.path.join(PAPER_DIR, pid + ".jpg"), quality=88, subsampling=2)
    # the lines as sampled points, a few per line: enough for both renderers to interpolate
    sx = [round(x) for x in np.linspace(0, W - 1, 13)]
    entry = dict(id=pid, name=a.name, file=pid + ".jpg", width=W, height=H, x_start=round(x_start, 1),
                 x_end=round(x_end, 1), skip=a.skip, sample_x=sx,
                 rules=[[round(float(np.polyval(r["c"], x)), 1) for x in sx] for r in rules])
    jpath = os.path.join(PAPER_DIR, "papers.json")
    papers = []
    if os.path.exists(jpath):
        with open(jpath, encoding="utf-8") as fh:
            papers = [p for p in json.load(fh) if p["id"] != pid]
    papers.append(entry)
    with open(jpath, "w", encoding="utf-8") as fh:
        json.dump(papers, fh, ensure_ascii=False, indent=1)
    print(f"{pid}: {len(rules)} ruled lines about {gap}px apart, written from x={x_start:.0f} to x={x_end:.0f}")

    if a.debug:
        dbg = img.copy(); d = ImageDraw.Draw(dbg)
        for i, r in enumerate(rules):
            pts = [(x, float(np.polyval(r["c"], x))) for x in range(int(x_start), int(x_end), 20)]
            d.line(pts, fill=(255, 0, 0) if i >= a.skip else (255, 160, 0), width=3)
        d.line([(x_start, 0), (x_start, H)], fill=(0, 200, 0), width=3)
        d.line([(x_end, 0), (x_end, H)], fill=(0, 200, 0), width=3)
        dbg.save(pid + "_debug.png")
        print(f"lines drawn on {pid}_debug.png")


if __name__ == "__main__":
    main()
