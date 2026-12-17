"""Reel graphic clips: reels/<id>/graphics.json → vertical clips in reels/<id>/broll/ (1080×1920, 30 fps).

The vertical sibling of template/longform/graphics.py (same brand, same bundled map outlines, same encoding idea),
laid out for the reel frame: content between the top safe zone (220 px) and the caption band (centred at 62 %),
small print above the bottom safe zone (380 px). Use a clip in reel.json as b-roll with "grade": false.

  region  a share by place: small label, the number in gold (the one focus), a title in white, an optional detail
          in Lora italic cream, and a map below that zooms from the world to `view` with `countries` in cream
          (`also` faint beige). No `countries`: the world stays dim (e.g. "no country": gold and Bitcoin).
  donut   shares: earlier slices beige (60 %), the `focus` slice gold and sweeping in, later ones empty; the
          focus value in white, its title and detail below. Angles = value / sum, so rounded shares that add to
          98 or 101 still close the circle.
  slide   a phrase on its own screen: small label (taupe), the headline in white, centred and wrapped, with an
          optional `gold` word or phrase (the one focus) and an optional `sub` line in Lora italic cream.
  "logos" (a separate section): a company logo file (PNG/JPG, any background) → broll/logo_<name>.png, the mark
          alone in one brand colour (cream by default) on transparency, trimmed. The background is whatever is
          near white or near a light grey checkerboard; white parts inside a coloured mark stay cut out.
Every clip animates for about a second, then holds its last frame for `hold` seconds (a beat trims it to its line).
Deterministic; a clip is rebuilt only when its spec changes.
Tracker figures are written as [[metric.variant]] tokens, as in reel.json, and filled from the reel's numbers.json
(the metric must be used in reel.json too, so `numbers resolve` calculates it; private figures need the approval).

  python template/scripts/reel_graphics.py reels/<id>        (npm run graphics -- <id>)
"""
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "longform"))
from graphics import world  # noqa: E402  (bundled Natural Earth outlines, decoded once)

W, H, FPS = 1080, 1920, 30
FONTS = Path(__file__).resolve().parents[1] / "fonts"
POPPINS = FONTS / "poppins-latin-600-normal.ttf"
LORA = FONTS / "lora-latin-500-italic.ttf"
BG, GOLD, CREAM, WHITE, BEIGE, TAUPE, TRACK = "#171513", "#FF8A4C", "#FAF6F0", "#FAF6F0", "#BDB4A8", "#BDB4A8", "#36312B"
TOP, CAPTION_TOP, NOTE_Y = 250, 1090, 1490      # content starts below the top safe zone, stops above the captions
VERSION = 1


def font(path, size):
    return ImageFont.truetype(str(path), size)


def ease(t):
    t = max(0.0, min(1.0, t))
    return 1 - (1 - t) ** 3


def mix(c, a):
    c, b = c.lstrip("#"), BG.lstrip("#")
    return tuple(round(int(b[i:i + 2], 16) + (int(c[i:i + 2], 16) - int(b[i:i + 2], 16)) * a) for i in (0, 2, 4))


def fit(d, text, path, size, max_w):
    f = font(path, size)
    while d.textlength(text, font=f) > max_w and size > 20:
        size -= 2
        f = font(path, size)
    return f


def centred(d, y, text, f, fill):
    d.text(((W - d.textlength(text, font=f)) / 2, y), text, font=f, fill=fill)


def head(d, spec, title, detail, value, value_col, t, y=TOP, vsize=200):
    """Label, value, title, detail: the text block both kinds share. Returns the y below it."""
    a, b = ease(t / 0.45), ease((t - 0.15) / 0.45)
    rise = round((1 - ease(t / 0.6)) * 20)
    if spec.get("label"):
        centred(d, y, spec["label"].upper(), font(POPPINS, 32), mix(TAUPE, a))
        y += 56
    centred(d, y + rise, value, fit(d, value, POPPINS, vsize, W - 160), mix(value_col, a))
    y += round(vsize * 1.3)
    if title:
        centred(d, y, title, fit(d, title, POPPINS, 68, W - 140), mix(WHITE, b))
        y += 88
    if detail:
        centred(d, y, detail, fit(d, detail, LORA, 42, W - 140), mix(CREAM, b))
        y += 62
    return y


def region_frame(spec, t):
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    y = head(d, spec, spec.get("title"), spec.get("detail"), spec["value"], GOLD, t)
    # The map: between the text block and the caption band, eased from the whole world to `view`.
    m0, m1 = y + 30, CAPTION_TOP - 20
    mw, mh = W - 80, m1 - m0
    anim = float(spec.get("anim", 1.4))
    z = ease(t / anim)
    w0 = (-170.0, -58.0, 190.0, 84.0)
    v = spec.get("view") or w0
    aspect = mw / mh * 0.82                               # 0.82 ≈ cos(latitude): mid-latitudes not stretched
    cxv, cyv, wv, hv = (v[0] + v[2]) / 2, (v[1] + v[3]) / 2, v[2] - v[0], v[3] - v[1]
    if wv / hv < aspect:
        wv = hv * aspect
    else:
        hv = wv / aspect
    tgt = (cxv - wv / 2, cyv - hv / 2, cxv + wv / 2, cyv + hv / 2)
    ww, wh = w0[2] - w0[0], w0[3] - w0[1]                 # the world, also fitted to the map box
    if ww / wh < aspect:
        ww = wh * aspect
    else:
        wh = ww / aspect
    wcx, wcy = (w0[0] + w0[2]) / 2, (w0[1] + w0[3]) / 2
    start = (wcx - ww / 2, wcy - wh / 2, wcx + ww / 2, wcy + wh / 2)
    vb = [start[i] + (tgt[i] - start[i]) * z for i in range(4)]
    proj = lambda lon, lat: (40 + (lon - vb[0]) / (vb[2] - vb[0]) * mw, m0 + (vb[3] - lat) / (vb[3] - vb[1]) * mh)
    hi, also = set(spec.get("countries", [])), set(spec.get("also", []))
    c = ease((t - anim * 0.5) / 0.6)
    layer = Image.new("RGB", (W, H), BG)
    ld = ImageDraw.Draw(layer)
    for name, rings in world().items():
        fill = mix(CREAM, 0.3 + 0.7 * c) if name in hi else mix(BEIGE, 0.12 + 0.16 * c) if name in also else TRACK
        for (lo0, la0, lo1, la1), r in rings:
            if lo1 < vb[0] or lo0 > vb[2] or la1 < vb[1] or la0 > vb[3]:
                continue
            (bx0, by0), (bx1, by1) = proj(lo0, la1), proj(lo1, la0)
            if bx1 - bx0 < 1.5 and by1 - by0 < 1.5:
                continue
            pts, last = [], None
            for lon, lat in r:
                q = proj(lon, lat)
                if last is None or abs(q[0] - last[0]) + abs(q[1] - last[1]) > 1.0:
                    pts.append(q)
                    last = q
            if len(pts) >= 3:
                big = bx1 - bx0 > 20 or by1 - by0 > 20
                ld.polygon(pts, fill=fill, outline=BG if big else None)
    box = (0, int(m0), W, int(m1))                        # the map is clipped to its box (no bleed into the text)
    img.paste(layer.crop(box), box[:2])
    if spec.get("note"):
        centred(d, NOTE_Y, spec["note"], font(POPPINS, 26), TAUPE)
    return img


def donut_frame(spec, t):
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    sl = spec["slices"]
    total = sum(x["value"] for x in sl)
    fi = spec.get("focus", 0)
    cx, cy, r, hole = W / 2, TOP + 215, 205, 122
    box = [cx - r, cy - r, cx + r, cy + r]
    sweep = ease(t / float(spec.get("anim", 1.0)))
    ang = -90.0
    for i, x in enumerate(sl):
        span = 360.0 * x["value"] / total
        if i < fi:
            d.pieslice(box, ang, ang + span, fill=mix(BEIGE, 0.6))
        else:
            d.pieslice(box, ang, ang + span, fill=TRACK)
            if i == fi and sweep > 0:
                d.pieslice(box, ang, ang + span * sweep, fill=GOLD)
        ang += span
    d.ellipse([cx - hole, cy - hole, cx + hole, cy + hole], fill=BG)
    if spec.get("label"):                                  # label inside the hole, small
        a = ease(t / 0.45)
        lab = str(spec["label"])
        lab = lab if any(ch.isdigit() for ch in lab) else lab.upper()   # a figure stays as written (€128k, not €128K)
        d.text((cx - d.textlength(lab, font=font(POPPINS, 26)) / 2, cy - 16), lab, font=font(POPPINS, 26), fill=mix(TAUPE, a))
    cur = sl[fi]
    head(d, {}, cur.get("title"), cur.get("detail"), f'{cur["value"]:g}%', WHITE, t, y=cy + r + 22, vsize=160)
    if spec.get("note"):
        centred(d, NOTE_Y, spec["note"], font(POPPINS, 26), TAUPE)
    return img


def wrap(d, text, f, max_w):
    lines = []
    for para in text.split("\n"):
        cur = ""
        for word in para.split():
            trial = f"{cur} {word}".strip()
            if cur and d.textlength(trial, font=f) > max_w:
                lines.append(cur)
                cur = word
            else:
                cur = trial
        lines.append(cur)
    return lines


def slide_frame(spec, t):
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    size = int(spec.get("size", 104))
    hf = font(POPPINS, size)
    lines = wrap(d, spec["headline"], hf, W - 160)
    lh = round(size * 1.2)
    total = lh * len(lines) + (70 if spec.get("label") else 0) + (96 if spec.get("sub") else 0)
    a, b = ease(t / 0.45), ease((t - 0.2) / 0.45)
    y = (TOP + CAPTION_TOP - total) / 2 + round((1 - ease(t / 0.6)) * 20)
    if spec.get("label"):
        centred(d, y, spec["label"].upper(), font(POPPINS, 32), mix(TAUPE, a))
        y += 70
    flat = " ".join(lines)                                  # the gold phrase may wrap: colour by position in the text
    g0 = flat.find(spec["gold"]) if spec.get("gold") else -1
    g1 = g0 + len(spec.get("gold", ""))
    pos = 0
    for line in lines:
        x = (W - d.textlength(line, font=hf)) / 2
        a0, a1 = (max(g0, pos) - pos, min(g1, pos + len(line)) - pos) if g0 >= 0 else (0, 0)
        a0, a1 = (a0, a1) if a1 > a0 else (len(line), len(line))
        for part, col in ((line[:a0], WHITE), (line[a0:a1], GOLD), (line[a1:], WHITE)):
            if part:
                d.text((x, y), part, font=hf, fill=mix(col, a))
                x += d.textlength(part, font=hf)
        pos += len(line) + 1
        y += lh
    if spec.get("sub"):
        centred(d, y + 26, spec["sub"], fit(d, spec["sub"], LORA, 48, W - 140), mix(CREAM, b))
    if spec.get("note"):
        centred(d, NOTE_Y, spec["note"], font(POPPINS, 26), TAUPE)
    return img


KINDS = {"region": region_frame, "donut": donut_frame, "slide": slide_frame}


def render_clip(spec, out):
    hold, anim = float(spec.get("hold", 20)), 1.4 if spec["type"] == "region" else 1.0
    n = round((anim + 0.6) * FPS)
    tmp = out.with_suffix(".tmp.mp4")
    p = subprocess.Popen(["ffmpeg", "-hide_banner", "-nostdin", "-y", "-loglevel", "error",
                          "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
                          "-vf", f"tpad=stop_mode=clone:stop_duration={hold:.2f},format=yuv420p",
                          "-c:v", "libx264", "-preset", "veryfast", "-tune", "stillimage", "-crf", "16",
                          "-r", str(FPS), str(tmp)], stdin=subprocess.PIPE)
    try:
        for i in range(n):
            p.stdin.write(KINDS[spec["type"]](spec, i / FPS).tobytes())
        p.stdin.close()
        if p.wait() != 0:
            raise SystemExit(f"ffmpeg failed on {out.name}")
        tmp.replace(out)
    finally:
        if p.poll() is None:
            p.kill()
        tmp.unlink(missing_ok=True)


TOKEN = re.compile(r"\[\[([A-Za-z0-9_.\-]+)\]\]")


def fill_numbers(v, reel_dir):
    """Replace [[metric.variant]] tokens with the values in reels/<id>/numbers.json (same rules as numbers.mjs)."""
    if not TOKEN.search(json.dumps(v)):
        return v
    file = Path(reel_dir) / "numbers.json"
    if not file.exists():
        raise SystemExit(f"graphics.json uses [[…]] tracker numbers but {file} is missing. Run: npm run numbers -- resolve {Path(reel_dir).name}")
    metrics = json.loads(file.read_text(encoding="utf8")).get("metrics", {})

    def value(tok, whole):
        mid, _, variant = tok.partition(".")
        m = metrics.get(mid)
        if not m:
            raise SystemExit(f"[[{tok}]] is not in numbers.json: use the metric in reel.json too, then npm run numbers -- resolve {Path(reel_dir).name}")
        if not m.get("public") and not m.get("approved"):
            raise SystemExit(f"[[{tok}]] is a private figure ({m.get('label')}): it needs the owner's approval for this post")
        if variant:
            if variant not in m.get("variants", {}):
                raise SystemExit(f'[[{tok}]]: "{mid}" has no variant "{variant}"')
            return m["variants"][variant]
        return m["value"] if whole and isinstance(m.get("value"), (int, float)) else m.get("display")

    def walk(x):
        if isinstance(x, str):
            w = TOKEN.fullmatch(x)
            return value(w.group(1), True) if w else TOKEN.sub(lambda k: str(value(k.group(1), False)), x)
        if isinstance(x, list):
            return [walk(i) for i in x]
        if isinstance(x, dict):
            return {k: walk(i) for k, i in x.items()}
        return x

    return walk(v)


def load_clips(reel_dir):
    spec_path = Path(reel_dir) / "graphics.json"
    if not spec_path.exists():
        raise SystemExit(f"{spec_path}: not found")
    return fill_numbers(json.loads(spec_path.read_text(encoding="utf8"))["clips"], reel_dir)


def mono_logo(src, out, colour=CREAM, max_w=640):
    """A logo in one colour on transparency: opacity = how far each pixel is from white (times its own alpha),
    with the near-white / light-grey background cut. Trimmed to the mark, at most `max_w` px wide (never enlarged)."""
    im = Image.open(src).convert("RGBA")
    px = im.load()
    W_, H_ = im.size
    r, g, b = (int(colour.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4))
    out_im = Image.new("RGBA", im.size, (r, g, b, 0))
    po = out_im.load()
    for y in range(H_):
        for x in range(W_):
            R, G, B, A = px[x, y]
            d = max(255 - R, 255 - G, 255 - B) / 255            # 0 = white, 1 = black or a saturated colour
            sat = (max(R, G, B) - min(R, G, B)) / 255
            d = max(d if sat > 0.12 else d, sat)
            a = max(0.0, min(1.0, (d - 0.24) / 0.36)) * (A / 255)   # light greys (checkerboards) → 0
            po[x, y] = (r, g, b, round(a * 255))
    box = out_im.getbbox()
    if box:
        out_im = out_im.crop(box)
    if out_im.width > max_w:
        out_im = out_im.resize((max_w, round(out_im.height * max_w / out_im.width)), Image.LANCZOS)
    out_im.save(out)


def build_logos(reel_dir, spec, force=False):
    out_dir = reel_dir / "broll"
    cache_dir = reel_dir / "build" / "graphics-cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    for name, ls in spec.items():
        src = reel_dir / ls["file"]
        if not src.exists():
            raise SystemExit(f"logos.{name}: {src} not found")
        key = hashlib.sha256(json.dumps([VERSION, ls, src.stat().st_size, int(src.stat().st_mtime)], sort_keys=True).encode()).hexdigest()[:16]
        out, stamp = out_dir / f"logo_{name}.png", cache_dir / f"logo_{name}.key"
        if not force and out.exists() and stamp.exists() and stamp.read_text() == key:
            print(f"  = logo_{name}.png (unchanged)")
            continue
        mono_logo(src, out, {"cream": CREAM, "white": WHITE, "beige": BEIGE}[ls.get("colour", "cream")])
        stamp.write_text(key)
        print(f"  ↻ logo_{name}.png")


def build(reel_dir, force=False):
    reel_dir = Path(reel_dir)
    spec = json.loads((reel_dir / "graphics.json").read_text(encoding="utf8")) if (reel_dir / "graphics.json").exists() else {}
    (reel_dir / "broll").mkdir(exist_ok=True)
    if spec.get("logos"):
        build_logos(reel_dir, spec["logos"], force)
    if not spec.get("clips"):
        return
    clips = load_clips(reel_dir)
    out_dir = reel_dir / "broll"
    out_dir.mkdir(exist_ok=True)
    cache_dir = reel_dir / "build" / "graphics-cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    for name, spec in clips.items():
        if spec.get("type") not in KINDS:
            raise SystemExit(f"{name}: type must be one of {', '.join(KINDS)}")
        key = hashlib.sha256(json.dumps([VERSION, spec], sort_keys=True).encode()).hexdigest()[:16]
        out, stamp = out_dir / f"{name}.mp4", cache_dir / f"{name}.key"
        if not force and out.exists() and stamp.exists() and stamp.read_text() == key:
            print(f"  = {name}.mp4 (unchanged)")
            continue
        render_clip(spec, out)
        stamp.write_text(key)
        print(f"  ↻ {name}.mp4")


def still(spec, t=3.0):
    return KINDS[spec["type"]](spec, t)


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if not args:
        raise SystemExit("usage: npm run graphics -- <reel id> [--force]")
    d = Path(args[0])
    build(d if d.exists() else Path("reels") / args[0], force="--force" in sys.argv)
