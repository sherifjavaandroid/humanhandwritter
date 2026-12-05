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
from PIL import Image, ImageOps, ImageDraw
from paper import detect_rules, rules_over, smooth_rules, guess_rotation, turn

HERE = os.path.dirname(os.path.abspath(__file__))
PAPER_DIR = os.path.join(HERE, "web", "papers")
OUT_W = 1800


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
    img = turn(img, rot)
    if a.mirror:
        img = ImageOps.mirror(img)
    img = img.resize((OUT_W, round(img.height * OUT_W / img.width)), Image.LANCZOS)
    W, H = img.size
    gray = np.asarray(img.convert("L"))
    rules, x_start, x_end, gap = detect_rules(gray)
    ys, gaps = smooth_rules(rules_over(rules, W), x_start, x_end)
    if len(rules) < 8:
        sys.exit(f"only {len(rules)} ruled lines were found; is the page lit evenly and in focus?")

    pid = a.id or re.sub(r"[^a-z0-9]+", "-", a.name.lower()).strip("-")[:40] or "paper"
    os.makedirs(PAPER_DIR, exist_ok=True)
    img.save(os.path.join(PAPER_DIR, pid + ".jpg"), quality=88, subsampling=2)
    # the lines as sampled points, a few per line: enough for both renderers to interpolate
    sx = [round(x) for x in np.linspace(0, W - 1, 13)]
    entry = dict(id=pid, name=a.name, file=pid + ".jpg", width=W, height=H, x_start=round(x_start, 1),
                 x_end=round(x_end, 1), skip=a.skip, sample_x=sx,
                 rules=[[round(float(r[x]), 1) for x in sx] for r in ys],
                 gaps=[[round(float(r[x]), 2) for x in sx] for r in gaps])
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
        for i, r in enumerate(ys):
            pts = [(x, float(r[x])) for x in range(int(x_start), int(x_end), 20)]
            d.line(pts, fill=(255, 0, 0) if i >= a.skip else (255, 160, 0), width=3)
        d.line([(x_start, 0), (x_start, H)], fill=(0, 200, 0), width=3)
        d.line([(x_end, 0), (x_end, H)], fill=(0, 200, 0), width=3)
        dbg.save(pid + "_debug.png")
        print(f"lines drawn on {pid}_debug.png")


if __name__ == "__main__":
    main()
