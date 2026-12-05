# Handwriting Studio

Turns typed notes into photos of a spiral notebook with the notes written out in messy, human-looking blue ballpoint.

## Online version

`web/handwriting_studio.html` is a browser-only port of the renderer (canvas, no server). It is published at
https://claude.ai/artifact/EpHCVnfukVHs6tMQJPwDqi and can be shared from that page's Share menu. Everything runs on the
viewer's own device, so it needs no hosting.

## Run the web app

```
python app.py
```

It opens http://127.0.0.1:8765/ in your browser. Paste your text, pick the number of pages and a handwriting style, press **Generate pages**, then save each page or download them all as a zip. Generated images are kept in the `output/` folder, one sub-folder per job.

Needs Python 3 with Pillow and numpy, plus the two small Arabic shaping packages:

```
pip install pillow numpy arabic-reshaper python-bidi
```

## Arabic

Arabic text is written joined up, right to left, and a page that is mostly Arabic becomes an Arabic notebook page with the
margin and the coil on the right. English words inside Arabic lines keep their place. Pick the Arabic hand separately from
the Latin one: Arslan Wessam (default, a real handwriting font), Harmattan (a plain school hand drawn with a ballpoint
line), Vibes (quick marker hand), Aref Ruqaa, Amiri and Scheherazade New.

The Arslan Wessam font (`fonts/ArslanWessamB.ttf`, from arfonts.net, licence unknown) is **not in this repository**: it is
git-ignored. Copy it into `fonts/` on every machine that should offer it. For the online page, run `python embed_fonts.py`
to embed it before publishing and `python embed_fonts.py --strip` before committing, so it never lands in the repo. Each word is written stroke by stroke, the pen lifting at letters that do not join, and every
stroke gets its own size, tilt and pressure. On Linux (where Pillow has the raqm layout engine, as on the server) all the
Arabic hands work; on Windows without raqm only Amiri is available, because the other fonts rely on OpenType shaping.

## Paper

The **Paper** picker offers the drawn notebook (default) or photos of real empty notebook pages. On a photo, the
writing is bent onto the photo's own ruled lines and darkens the paper the way ink would, so the photo's light and
shadows fall on it. A photo page holds fewer lines than the drawn one (about 27-29), so long texts need more pages.

### Several pages

When the text runs over more than one page, the pages alternate like a real spiral notebook: page 1 is the front of a
sheet (binding on the left, or on the right for an Arabic page), page 2 its back with the binding on the other side,
and so on. On the drawn notebook the coil, shadow, light and camera tilt move to the other side; on a photo paper the
photo is flipped (the writing never is) and its measured lines with it, so the text still sits on the lines and stops
short of the punched holes. Each page of a set also gets its own slight tilt and lighting, like separate photos.
Mirroring the photo mirrors anything else in it too (keyboard letters read backwards on the back pages). A photo of
your own paper is never flipped. `--one-side` on the command line turns the alternation off.

### Your own paper (web app)

The **Your own paper** card takes a photo of the viewer's own empty lined paper (camera or gallery on a phone). The
server finds its ruled lines and shows them on the photo (green: written on; orange: the top line, left empty). Then
choose where to write:

- **Whole page**: one page. A photo of an open notebook, whose lines stop in the middle, is taken as two pages.
- **Left page** / **Right page**: only that half of the photo.
- **Both pages**: the left page first, then the right; an Arabic page starts on the right page.
- **Drag on the photo** to mark exactly where to write; writing starts on the first line inside the box.

The turn buttons fix a photo taken sideways. Photos are kept in `uploads/` for 24 hours after their last use. The
whole photo is returned, without the close-up crop used for short notes on the built-in papers.

### Adding a built-in paper

To add a photo of an empty ruled page to the picker for everyone (lines straight-ish, whole page in view):

```
python add_paper.py photo.jpg --name "My notebook" --rotate cw --debug
```

`--rotate` turns the photo so the lines run across with the binding on the left (`cw`, `ccw`, `180` or `none`).
`--debug` saves `<id>_debug.png` with the lines that were found, to check them. The photo and its line positions go to
`web/papers/` (`papers.json`). The local app picks new papers up on restart; for the online page, copy the contents of
`papers.json` into the `PAPERS` constant in `web/handwriting_studio.html` and publish the `papers/` folder with it.

## Command line

```
python make_handwriting.py --text "hey how r u" --out note.jpg
python make_handwriting.py --file sample_text.txt --pages 6 --outdir result --gap 1 --seed 3
python make_handwriting.py --file sample_text.txt --pages 2 --outdir result --paper notebook-tabs
python make_handwriting.py --help
```

## From an image

The "From image" tab takes screenshots or photos of typed text (several at once, dropped, pasted or picked). The text is read
out of the images in the browser, numbered lists are turned into `1-` style answers, and the result lands in the text tab for
checking before generating. The local/server page reads with Tesseract.js on the viewer's device (the first use downloads about
15 MB). The online claude.ai version asks Claude to read the image instead, after the viewer allows it.

## Writing the text

- A line that starts with a number like `12-` begins a numbered answer. The number goes in the margin and the following lines of that answer are indented under the text.
- A line without a number continues the answer above it on a new ruled line.
- Blank lines are ignored. Use the "empty lines between answers" setting (`--gap` on the command line) for spacing.
- `Term: definition. Other term: definition` is split so each term starts a new line, like a student would write it. Pass `--raw` on the command line to turn that off.

## Settings

| Setting | What it does |
| --- | --- |
| Pages | The text is spread evenly over this many pages, breaking only between answers. 0 means as many pages as the text needs, each filled to the last line. |
| Fill the pages | On by default. The letters grow or shrink (and, if needed, the spacing between answers changes) so the requested pages come out full instead of leaving empty space at the bottom. `--no-fit` on the command line turns it off. |
| Hand (seed) | Any number. Same seed gives the same handwriting again, a different seed gives a different hand. |
| Messiness | 0 is neat, 1 is a quick, loose hand. The default 0.45 stays easy to read; letters never collide whatever the setting. |
| Letter size / width | Height of capitals relative to the line spacing, and how squeezed the letters are. |
| Ink colour | Any colour. Blue ballpoint, black, dark blue and red are one click away. |
| Handwriting style | Kalam (closest to the sample), Patrick Hand, Indie Flower, Handlee, Homemade Apple (cursive), plus the Windows fonts Ink Free and Segoe Print. Drop more `.ttf` files in `fonts/` and add them to `FONT_CHOICES` in `handwriting.py`. |

## Files

- `app.py` - local web server (standard library only)
- `web/index.html` - the page
- `handwriting.py` - the renderer (letters, paper, coil, camera)
- `make_handwriting.py` - command-line wrapper
- `add_paper.py` - turns a photo of an empty ruled page into a paper choice
- `paper.py` - finds the ruled lines in a paper photo (built-in papers and uploads)
- `web/papers/` - the paper photos and their measured lines
- `fonts/` - handwriting fonts (Google Fonts, open licences)
- `sample_text.txt` - the sample loaded into the editor
