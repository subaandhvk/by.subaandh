"""Animated text overlays for long form: keyword pop-ups, chapter titles, lower thirds and notes.

Each is drawn with PIL frame by frame on a transparent band at the output size and saved as an alpha clip
(QuickTime RLE) that render.py lays over the picture with `movie=`. The motion is calm on purpose: masked rises,
wipes and line draws eased like GSAP's power3.out, a short exit; no whooshes, shakes, glitches or blur.
Brand: Poppins for words, Lora italic for the one `*accent*` word, gold only for the one line or rule.
Clips are cached in build/motion/ by their content, so a re-render reuses them.
"""
import hashlib
import json
import re
import subprocess
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFont

FPS = 30
FONTS = Path(__file__).resolve().parents[1] / "fonts"
POPPINS = FONTS / "poppins-latin-600-normal.ttf"
LORA = FONTS / "lora-latin-500-italic.ttf"
BG, GOLD, CREAM, WHITE, TAUPE = (15, 46, 43), (198, 161, 91), (245, 240, 232), (245, 240, 232), (159, 179, 172)
OUT_S = 0.3        # exit length
VERSION = 2   # 2: emerald brand colours (17 Dec 2026)


class MotionError(Exception):
    pass


def ease(t):
    t = max(0.0, min(1.0, t))
    return 1 - (1 - t) ** 3


def ease_io(t):
    t = max(0.0, min(1.0, t))
    return 4 * t ** 3 if t < 0.5 else 1 - (-2 * t + 2) ** 3 / 2


_fonts = {}


def font(path, size):
    key = (str(path), int(size))
    if key not in _fonts:
        _fonts[key] = ImageFont.truetype(str(path), max(1, int(size)))
    return _fonts[key]


def words_of(text):
    """'Your sheet is *lying* to you' → [('Your', False), …, ('lying', True), …]."""
    out, accent = [], False
    for tok in re.split(r"(\*)", text):
        if tok == "*":
            accent = not accent
            continue
        out += [(w, accent) for w in tok.split()]
    return out


def plain(text):
    return text.replace("*", "")


def measure(text, f):
    return ImageDraw.Draw(Image.new("L", (1, 1))).textlength(text, font=f)


def fade_alpha(img, a):
    """img with its alpha multiplied by a (0–1)."""
    if a >= 0.999:
        return img
    r, g, b, al = img.split()
    return Image.merge("RGBA", (r, g, b, al.point(lambda v: int(v * max(0.0, a)))))


def masked(layer, box):
    """layer with everything outside the rounded box (x0, y0, x1, y1, radius) made transparent."""
    m = Image.new("L", layer.size, 0)
    x0, y0, x1, y1, r = box
    if x1 > x0 and y1 > y0:
        ImageDraw.Draw(m).rounded_rectangle([x0, y0, x1, y1], radius=r, fill=255)
    r_, g, b, al = layer.split()
    return Image.merge("RGBA", (r_, g, b, ImageChops.multiply(al, m)))


def rgba(c, a):
    return (*c, int(255 * max(0.0, min(1.0, a))))


# ── the four overlays: each returns (band width, band height, frame(t) → RGBA image) ──────────────────────────────

def pop_frames(text, dur, k):
    """A keyword pop-up: the dark pill opens from the middle, the words rise into it one after another (the
    `*accent*` word in Lora italic cream), a short gold rule draws underneath; at the end it lifts and fades."""
    fs, fa = round(58 * k), round(64 * k)
    fp, fl = font(POPPINS, fs), font(LORA, fa)
    ws = words_of(text)
    if not ws:
        raise MotionError("a pop-up needs text")
    widths = [measure(w, fl if a else fp) for w, a in ws]
    space = measure(" ", fp)
    tw = sum(widths) + space * (len(ws) - 1)
    asc, desc = fp.getmetrics()
    padx, pady = round(46 * k), round(26 * k)
    pw, ph = round(tw + 2 * padx), round(asc + desc + 2 * pady)
    rule_w, rule_h, gap = round(120 * k), max(2, round(4 * k)), round(18 * k)
    lift = round(14 * k)
    bw, bh = pw + 8, ph + gap + rule_h + lift + 8
    bw, bh = bw + bw % 2, bh + bh % 2
    cx, top = bw / 2, lift + 4
    n = len(ws)

    def frame(t):
        img = Image.new("RGBA", (bw, bh), (0, 0, 0, 0))
        grow = ease(t / 0.35)
        cur_w = pw * (0.3 + 0.7 * grow)
        x0, x1 = cx - cur_w / 2, cx + cur_w / 2
        d = ImageDraw.Draw(img)
        d.rounded_rectangle([x0, top, x1, top + ph], radius=round(14 * k), fill=rgba(BG, 0.74 * min(1.0, t / 0.18)))
        txt = Image.new("RGBA", (bw, bh), (0, 0, 0, 0))
        dt_ = ImageDraw.Draw(txt)
        x = cx - tw / 2
        for i, ((w, acc), ww) in enumerate(zip(ws, widths)):
            p = ease((t - 0.12 - i * 0.06) / 0.38)
            y = top + pady + (1 - p) * (asc + desc) * 0.9
            if acc:                                   # Lora sits on the same baseline as Poppins
                y += asc - fl.getmetrics()[0]
            dt_.text((x, y), w, font=fl if acc else fp, fill=rgba(CREAM if acc else WHITE, p))
            x += ww + space
        img = Image.alpha_composite(img, masked(txt, (x0, top, x1, top + ph, round(14 * k))))
        rp = ease((t - 0.22 - n * 0.06) / 0.35)
        if rp > 0:
            ImageDraw.Draw(img).rectangle([cx - rule_w * rp / 2, top + ph + gap, cx + rule_w * rp / 2, top + ph + gap + rule_h],
                                          fill=rgba(GOLD, 1))
        e = ease((t - (dur - OUT_S)) / OUT_S)
        if e > 0:
            out = Image.new("RGBA", (bw, bh), (0, 0, 0, 0))
            out.paste(fade_alpha(img, 1 - e), (0, -round(lift * e)))
            return out
        return img
    return bw, bh, frame


def chapter_frames(num, title, dur, k):
    """A chapter title: 'CHAPTER n' closes its letter-spacing as it fades in, the title (Lora italic cream) rises
    word by word, a thin gold line draws out from the middle beneath it; everything fades at the end."""
    fl, ft = font(POPPINS, round(24 * k)), font(LORA, round(76 * k))
    label = f"CHAPTER {num}"
    ws = title.split()
    space = measure(" ", ft)
    widths = [measure(w, ft) for w in ws]
    tw = sum(widths) + space * (len(ws) - 1)
    asc, desc = ft.getmetrics()
    title_y, line_y = round(48 * k), round(48 * k + (asc + desc) * 1.08)
    line_w, line_h = round(140 * k), max(2, round(3 * k))
    bw = round(max(tw, measure(label, fl) + 20 * 14 * k) + 40 * k)
    bh = line_y + line_h + round(10 * k)
    bw, bh = bw + bw % 2, bh + bh % 2
    cx = bw / 2

    def frame(t):
        img = Image.new("RGBA", (bw, bh), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        a = ease(t / 0.5)
        track = (2 + 10 * (1 - ease(t / 0.7))) * k
        lw = sum(measure(c, fl) for c in label) + track * (len(label) - 1)
        x = cx - lw / 2
        for c in label:
            d.text((x, 0), c, font=fl, fill=rgba(TAUPE, a))
            x += measure(c, fl) + track
        txt = Image.new("RGBA", (bw, bh), (0, 0, 0, 0))
        dt_ = ImageDraw.Draw(txt)
        x = cx - tw / 2
        for i, (w, ww) in enumerate(zip(ws, widths)):
            p = ease((t - 0.15 - i * 0.07) / 0.45)
            dt_.text((x, title_y + (1 - p) * (asc + desc) * 0.8), w, font=ft, fill=rgba(CREAM, p))
            x += ww + space
        img = Image.alpha_composite(img, masked(txt, (0, title_y - 4 * k, bw, line_y - 2 * k, 0)))
        lp = ease_io((t - 0.35) / 0.5)
        if lp > 0:
            ImageDraw.Draw(img).rectangle([cx - line_w * lp / 2, line_y, cx + line_w * lp / 2, line_y + line_h], fill=rgba(GOLD, 1))
        e = ease((t - (dur - 0.35)) / 0.35)
        return fade_alpha(img, 1 - e) if e > 0 else img
    return bw, bh, frame


def card_frames(text, dur, k):
    """A lower third: the gold bar grows from its middle, the dark box wipes open to its right, the words slide in
    behind the wipe; at the end the box wipes shut and the bar shrinks."""
    ft = font(POPPINS, round(40 * k))
    tw = measure(plain(text), ft)
    asc, desc = ft.getmetrics()
    bar_w, bar_h = max(2, round(6 * k)), round(84 * k)
    pad = round(22 * k)
    box_x0 = bar_w
    box_w = round(tw + 2 * pad + 6 * k)
    bw, bh = box_x0 + box_w + 4, bar_h
    bw, bh = bw + bw % 2, bh + bh % 2
    ty = (bar_h - (asc + desc)) / 2

    def frame(t):
        img = Image.new("RGBA", (bw, bh), (0, 0, 0, 0))
        close = ease((t - (dur - OUT_S)) / OUT_S)
        g = ease(t / 0.25) * (1 - ease((t - (dur - 0.12)) / 0.12))
        wipe = ease((t - 0.12) / 0.4) * (1 - close)
        d = ImageDraw.Draw(img)
        if wipe > 0:
            d.rectangle([box_x0, 0, box_x0 + box_w * wipe, bar_h], fill=rgba(BG, 0.66))
            txt = Image.new("RGBA", (bw, bh), (0, 0, 0, 0))
            p = ease((t - 0.2) / 0.4)
            ImageDraw.Draw(txt).text((box_x0 + pad + (1 - p) * -28 * k, ty), plain(text), font=ft, fill=rgba(WHITE, p * (1 - close)))
            img = Image.alpha_composite(img, masked(txt, (box_x0, 0, box_x0 + box_w * wipe, bar_h, 0)))
        if g > 0:
            ImageDraw.Draw(img).rectangle([0, bar_h / 2 * (1 - g), bar_w, bar_h / 2 * (1 + g)], fill=rgba(GOLD, 1))
        return img
    return bw, bh, frame


def note_frames(text, dur, k):
    """A small note (e.g. 'Watch at *1.5×* for the best experience'): a dark pill slides down into place and fades
    in, the `*marked*` part in gold; it lifts and fades at the end."""
    fn = font(POPPINS, round(30 * k))
    ws = words_of(text)
    space = measure(" ", fn)
    widths = [measure(w, fn) for w, _ in ws]
    tw = sum(widths) + space * (len(ws) - 1)
    asc, desc = fn.getmetrics()
    padx, pady = round(26 * k), round(14 * k)
    drop = round(16 * k)
    pw, ph = round(tw + 2 * padx), round(asc + desc + 2 * pady)
    bw, bh = pw + 2, ph + drop + 2
    bw, bh = bw + bw % 2, bh + bh % 2

    def frame(t):
        p = ease(t / 0.45)
        e = ease((t - (dur - OUT_S)) / OUT_S)
        img = Image.new("RGBA", (bw, bh), (0, 0, 0, 0))
        y0 = drop * p - drop * e
        d = ImageDraw.Draw(img)
        d.rounded_rectangle([0, y0, pw, y0 + ph], radius=round(10 * k), fill=rgba(BG, 0.62))
        x = padx
        for (w, gold), ww in zip(ws, widths):
            d.text((x, y0 + pady), w, font=fn, fill=rgba(GOLD if gold else CREAM, 1))
            x += ww + space
        return fade_alpha(img, p * (1 - e))
    return bw, bh, frame


KINDS = {"pop": pop_frames, "chapter": chapter_frames, "card": card_frames, "note": note_frames}


def render(kind, args, dur, h, cache_dir):
    """The overlay's alpha clip for an output of height h (made if missing). Returns (path, band width, band height)."""
    k = h / 1080
    n = max(1, round(dur * FPS))
    key = hashlib.sha1(json.dumps([kind, args, round(dur, 3), h, FPS, VERSION]).encode()).hexdigest()[:12]
    cache_dir = Path(cache_dir)
    cache_dir.mkdir(parents=True, exist_ok=True)
    out = cache_dir / f"{kind}-{h}-{key}.mov"
    meta = out.with_suffix(".json")
    if out.exists() and meta.exists():
        m = json.loads(meta.read_text())
        return out, m["w"], m["h"]
    bw, bh, frame = KINDS[kind](*args, dur, k)
    tmp = out.with_suffix(".tmp.mov")
    p = subprocess.Popen(["ffmpeg", "-hide_banner", "-nostdin", "-y", "-loglevel", "error", "-f", "rawvideo",
                          "-pix_fmt", "rgba", "-s", f"{bw}x{bh}", "-r", str(FPS), "-i", "-",
                          "-c:v", "qtrle", "-pix_fmt", "argb", str(tmp)], stdin=subprocess.PIPE)
    try:
        for i in range(n):
            p.stdin.write(frame(i / FPS).tobytes())
        p.stdin.close()
        if p.wait() != 0:
            raise MotionError(f"ffmpeg failed on {out.name}")
        tmp.replace(out)
        meta.write_text(json.dumps({"w": bw, "h": bh}))
    finally:
        if p.poll() is None:
            p.kill()
        tmp.unlink(missing_ok=True)
    return out, bw, bh


def still(kind, args, dur, t, h=1080):
    """One frame on the brand background, for checks."""
    bw, bh, frame = KINDS[kind](*args, dur, h / 1080)
    img = Image.new("RGBA", (bw, bh), (*BG, 255))
    return Image.alpha_composite(img, frame(t)).convert("RGB")
