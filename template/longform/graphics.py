"""Long-form graphic clips: episodes/<id>/graphics.json → 16:9 clips in episodes/<id>/broll/, used with `> broll:`.

Drawn with Pillow in the brand (template/brand.css) at 3840×2160, then encoded by ffmpeg:
  stat   one number on its own screen: small label, the number in gold (the one focus), a title in white,
         an optional detail in Lora italic cream (the one accent) and optional small print in taupe.
  chart  a line from a data CSV, drawn up to a given row and held; the last point's value is labelled.
         Values come from the CSV exactly as written: nothing is interpolated or rounded differently.
         "label": false hides the end value (to show it on a later line, on the word).
         "marks": ["Feb 2025", …] rings those rows in cream, one after another once the line is there, each with
         its month (the line keeps the gold). "window": ["Dec 2025", "May 2026"] draws only those rows across the
         width, month names under each point (a close-up); "y_min" sets the bottom of the scale (default 0).
  bars   CSV rows as bars from 0, each labelled with its exact value; the `focus` row gold, the others beige.
  donut  shares: earlier slices beige, the `focus` slice gold, later ones empty; angles = value / sum.
  map    world map (bundled Natural Earth outlines) zooming to `view`; `countries` gold, `also` beige.
Layouts keep clear of the speaker's square: the bottom-left corner by default, the bottom-right one (a 450×450
zone) when the episode's style has "pip": {"corner": "right"}.
`"static": true` skips the animation (the same picture, held: for the line after). Otherwise each clip animates for about a second, then holds its last frame for `hold` seconds (a cutaway trims it to its line).
Deterministic: the same spec always gives the same frames. A clip is rebuilt only when its spec or data changes.
"""
import csv
import hashlib
import json
import re
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

W, H, FPS = 1920, 1080, 30   # layout units; clips are drawn at S× (3840×2160) so they stay sharp in a 4K render
S = 2
FONTS = Path(__file__).resolve().parents[1] / "fonts"
POPPINS = FONTS / "poppins-latin-600-normal.ttf"
LORA = FONTS / "lora-latin-500-italic.ttf"
BG, GOLD, CREAM, WHITE, BEIGE, TAUPE, TRACK = "#0F2E2B", "#C6A15B", "#F5F0E8", "#F5F0E8", "#9FB3AC", "#9FB3AC", "#24504B"
ANIM_S = 1.0
# Long-form episodes put the speaker in a square in a bottom corner (style "pip", render.py). Bottom-left (the
# default): layouts keep their content out of x < SAFE_X where y > SAFE_Y (layout units). Bottom-right (a clip spec
# then carries "_corner": "right", added by build()): out of x > W - ZONE where y > H - ZONE.
SAFE_X, SAFE_Y = 430, 680
ZONE = 450
VERSION = 7   # 7: emerald brand colours (17 Dec 2026)


class GraphicsError(Exception):
    pass


def font(path, size):
    return ImageFont.truetype(str(path), size * S)


class Canvas:
    """A frame drawn in layout units (1920×1080) at S× the pixels."""
    def __init__(self):
        self.img = Image.new("RGB", (W * S, H * S), BG)
        self.d = ImageDraw.Draw(self.img)

    def textlength(self, text, font):
        return self.d.textlength(text, font=font) / S

    def text(self, xy, text, font, fill):
        self.d.text((xy[0] * S, xy[1] * S), text, font=font, fill=fill)

    def line(self, pts, fill, width, joint=None):
        self.d.line([(x * S, y * S) for x, y in pts], fill=fill, width=width * S, joint=joint)

    def ellipse(self, box, fill):
        self.d.ellipse([v * S for v in box], fill=fill)

    def polygon(self, pts, fill, outline=None, width=1):
        self.d.polygon([(x * S, y * S) for x, y in pts], fill=fill, outline=outline, width=width * S)

    def rect(self, box, fill):
        self.d.rectangle([v * S for v in box], fill=fill)

    def ring(self, box, outline, width):
        self.d.ellipse([v * S for v in box], outline=outline, width=width * S)

    def pieslice(self, box, a0, a1, fill):
        self.d.pieslice([v * S for v in box], a0, a1, fill=fill)


def ease(t):
    t = max(0.0, min(1.0, t))
    return 1 - (1 - t) ** 3


def mix(c, a):
    """Colour c faded toward the background by alpha a (frames are opaque RGB)."""
    c, b = c.lstrip("#"), BG.lstrip("#")
    return tuple(round(int(b[i:i + 2], 16) + (int(c[i:i + 2], 16) - int(b[i:i + 2], 16)) * a) for i in (0, 2, 4))


def centred(d, y, text, f, fill):
    w = d.textlength(text, font=f)
    d.text(((W - w) / 2, y), text, font=f, fill=fill)


def fit(d, text, path, size, max_w):
    f = font(path, size)
    while d.textlength(text, font=f) > max_w and size > 20:
        size -= 2
        f = font(path, size)
    return f


def right(spec):
    return spec.get("_corner") == "right"


def note_at(d, spec, nf):
    """Small print bottom-right, or just left of the square when the square is bottom-right."""
    x_end = W - ZONE - 40 if right(spec) else W - 80
    d.text((x_end - d.textlength(spec["note"], font=nf), H - 70), spec["note"], font=nf, fill=TAUPE)


def stat_frame(spec, t):
    d = Canvas()
    mw = W - 2 * (ZONE + 30) if right(spec) else W - 300     # lines low on the screen stay clear of the square
    a = ease(t / 0.45)
    rise = round((1 - ease(t / 0.6)) * 24)
    y = 250
    if spec.get("label"):
        centred(d, y, spec["label"].upper(), font(POPPINS, 34), mix(TAUPE, a))
    vf = fit(d, spec["value"], POPPINS, 230, W - 300)
    m = re.match(r"^(\D*)(\d[\d,]*)(\D*)$", spec["value"])
    if m and spec.get("count", True):                     # the number counts up to the value as written
        target = int(m.group(2).replace(",", ""))
        cur = round(target * ease(t / 0.9))
        txt = f"{m.group(1)}{cur:,}{m.group(3)}" if "," in m.group(2) else f"{m.group(1)}{cur}{m.group(3)}"
        x0 = (W - d.textlength(spec["value"], font=vf)) / 2  # left edge fixed: the number doesn't wobble as it grows
        d.text((x0, y + 60 + rise), txt, font=vf, fill=mix(GOLD, a))
    else:
        centred(d, y + 60 + rise, spec["value"], vf, mix(GOLD, a))
    b = ease((t - 0.15) / 0.45)
    if spec.get("title"):
        centred(d, y + 350, spec["title"], fit(d, spec["title"], POPPINS, 76, mw), mix(WHITE, b))
    if spec.get("detail"):
        centred(d, y + 455, spec["detail"], fit(d, spec["detail"], LORA, 46, mw), mix(CREAM, b))
    if spec.get("note"):
        centred(d, H - 110, spec["note"], font(POPPINS, 26), mix(TAUPE, b))
    return d.img


def read_csv(path, x, y):
    with open(path, newline="", encoding="utf8") as fh:
        rows = list(csv.DictReader(fh))
    if not rows or x not in rows[0] or y not in rows[0]:
        raise GraphicsError(f"{path.name}: needs columns '{x}' and '{y}'")
    out = []
    for i, r in enumerate(rows, 2):
        try:
            out.append((r[x], float(r[y])))
        except ValueError:
            raise GraphicsError(f"{path.name} line {i}: '{r[y]}' is not a number")
    return out


def euro(v):
    return f"€{v:,.0f}"


def chart_frame(spec, rows, t):
    d = Canvas()
    labels = [r[0] for r in rows]
    win = spec.get("window")
    w0, w1 = (labels.index(win[0]), labels.index(win[1])) if win else (0, len(rows) - 1)
    end = labels.index(spec["to"]) if spec.get("to") else w1
    start = labels.index(spec["from"]) if spec.get("from") else w0
    top, lo = spec.get("y_max") or max(v for _, v in rows[w0:w1 + 1]), float(spec.get("y_min", 0))
    x0, x1, y0, y1 = (250, W - ZONE - 40, H - 190, 200) if right(spec) else (470, W - 260, H - 190, 200)
    px = lambda i: x0 + (x1 - x0) * (i - w0) / (w1 - w0)
    py = lambda v: y0 - (y0 - y1) * (v - lo) / (top - lo)
    small = font(POPPINS, 28)
    for g in spec.get("grid", []):                      # horizontal guides, e.g. [50000, 100000]
        gy = py(g)
        d.line([(x0, gy), (x1, gy)], fill=TRACK, width=2)
        d.text((x0 - 20 - d.textlength(euro(g), font=small), gy - 18), euro(g), font=small, fill=TAUPE)
    seen = set()
    first_jan = next((i for i, lab in enumerate(labels) if lab.startswith("Jan")), None)
    for i, lab in enumerate(labels):                    # one year label per January (and the first month, if not crowded)
        if win:                                         # a close-up: every month named, the year under the first and Jan
            if w0 <= i <= w1:
                mo, yr = lab.split()[0], lab.split()[-1]
                d.text((px(i) - d.textlength(mo, font=small) / 2, y0 + 24), mo, font=small, fill=TAUPE)
                if i == w0 or mo == "Jan":
                    d.text((px(i) - d.textlength(yr, font=small) / 2, y0 + 62), yr, font=small, fill=TAUPE)
            continue
        yr = lab.split()[-1]
        crowded = i == 0 and first_jan is not None and first_jan < 6
        if yr not in seen and (lab.startswith("Jan") or (i == 0 and not crowded)):
            seen.add(yr)
            d.text((px(i) - d.textlength(yr, font=small) / 2, y0 + 24), yr, font=small, fill=TAUPE)
    if spec.get("title"):
        d.text((x0, 90), spec["title"], font=font(POPPINS, 44), fill=WHITE)
    # The line: already drawn part (from the previous clip) at once, the new part grows.
    anim = float(spec.get("anim", ANIM_S))
    k = start + (end - start) * ease(t / anim)
    pts = [(px(i), py(rows[i][1])) for i in range(w0, int(k) + 1)]
    if k < end and int(k) + 1 < len(rows):
        f = k - int(k)
        (ax, ay), (bx, by) = (px(int(k)), py(rows[int(k)][1])), (px(int(k) + 1), py(rows[int(k) + 1][1]))
        pts.append((ax + (bx - ax) * f, ay + (by - ay) * f))
    if len(pts) > 1:
        d.line(pts, fill=GOLD, width=7, joint="curve")
    ex, ey = pts[-1]
    d.ellipse([ex - 11, ey - 11, ex + 11, ey + 11], fill=GOLD)
    for j, m in enumerate(spec.get("marks", [])):       # rings on the named rows, once the line has reached them
        i = labels.index(m)
        a = ease((t - anim - 0.15 - 0.3 * j) / 0.4)
        if a <= 0 or i > k or not w0 <= i <= w1:
            continue
        cx, cy, r = px(i), py(rows[i][1]), 20 + (1 - a) * 18
        d.ring([cx - r, cy - r, cx + r, cy + r], outline=mix(CREAM, a), width=4)
        d.text((cx - d.textlength(m, font=small) / 2, cy + 34), m, font=small, fill=mix(CREAM, a))
    # The value of the last point, once the line has arrived (exactly the CSV value).
    a = ease((t - anim) / 0.35) if spec.get("label", True) else 0
    if a > 0:
        val, lab = euro(rows[end][1]), rows[end][0]
        big, sm = font(POPPINS, 64), font(POPPINS, 30)
        vw = max(d.textlength(val, font=big), d.textlength(lab, font=sm))
        beside = ex + 28 + vw <= W - 60 and not (right(spec) and ex + 28 + vw > W - ZONE and max(y1 - 60, ey - 100) + 110 > H - ZONE)
        if beside:                                      # room on the right: beside the point
            tx, ty = ex + 28, max(y1 - 60, ey - 100)
        else:                                           # near the edge: above-left, where a rising line isn't
            tx, ty = ex - 28 - vw, ey - 170
        d.text((tx, ty), val, font=big, fill=mix(WHITE, a))
        d.text((tx, ty + 76), lab, font=sm, fill=mix(BEIGE, a))
    if spec.get("note"):
        d.text((x0, H - 90), spec["note"], font=font(POPPINS, 26), fill=TAUPE)
    return d.img


def bars_frame(spec, rows, t):
    """Month-end values as bars, each labelled with its exact value; the `focus` row in gold, the rest beige."""
    d = Canvas()
    labels = [r[0] for r in rows]
    a_i = labels.index(spec["from"]) if spec.get("from") else 0
    b_i = labels.index(spec["to"]) if spec.get("to") else len(rows) - 1
    sel = rows[a_i:b_i + 1]
    top = spec.get("y_max") or max(v for _, v in sel) * 1.12
    x0, x1, y0, y1 = (200, W - ZONE - 30, H - 200, 250) if right(spec) else (470, W - 120, H - 200, 250)
    n = len(sel)
    slot = (x1 - x0) / n
    bw = slot * 0.62
    py = lambda v: y0 - (y0 - y1) * v / top
    if spec.get("title"):
        d.text((x0, 100), spec["title"], font=font(POPPINS, 44), fill=WHITE)
    small, tiny = font(POPPINS, 26), font(POPPINS, 22)
    for g in spec.get("grid", []):
        gy = py(g)
        d.line([(x0, gy), (x1, gy)], fill=TRACK, width=2)
        d.text((x0 - 14 - d.textlength(euro(g), font=tiny), gy - 14), euro(g), font=tiny, fill=TAUPE)
    anim = float(spec.get("anim", ANIM_S))
    for i, (lab, v) in enumerate(sel):
        g = ease((t - i * anim / max(n, 1) * 0.6) / (anim * 0.5))   # bars rise one after another
        cx = x0 + slot * (i + 0.5)
        focus = lab == spec.get("focus")
        colour = GOLD if focus else BEIGE
        top_y = y0 - (y0 - py(v)) * g
        if g > 0:
            d.rect([cx - bw / 2, top_y, cx + bw / 2, y0], fill=mix(colour, 1.0 if focus else 0.6))
        if g >= 0.999:
            val = euro(v)
            f = small if focus else tiny
            d.text((cx - d.textlength(val, font=f) / 2, top_y - (40 if focus else 34)), val, font=f,
                   fill=WHITE if focus else BEIGE)
        mon, yr = lab.split()[0], lab.split()[-1]
        d.text((cx - d.textlength(mon, font=tiny) / 2, y0 + 18), mon, font=tiny, fill=WHITE if focus else TAUPE)
        if i == 0 or mon == "Jan":
            d.text((cx - d.textlength(yr, font=tiny) / 2, y0 + 48), yr, font=tiny, fill=TAUPE)
    if spec.get("note"):
        d.text((x0, H - 90), spec["note"], font=font(POPPINS, 26), fill=TAUPE)
    return d.img


def donut_frame(spec, t):
    """Shares as a donut: earlier slices beige (60 %), the `focus` slice gold and sweeping in, later ones empty
    track. Angles are each value over the sum, so rounded figures that add to 101 still close the circle."""
    d = Canvas()
    sl = spec["slices"]
    total = sum(x["value"] for x in sl)
    fi = spec.get("focus", 0)
    cx, cy, r, hole = (620 if right(spec) else 800), H / 2 + 20, 330, 190
    box = [cx - r, cy - r, cx + r, cy + r]
    sweep = ease(t / float(spec.get("anim", ANIM_S)))
    ang = -90.0
    for i, x in enumerate(sl):
        span = 360.0 * x["value"] / total
        if i < fi:
            d.pieslice(box, ang, ang + span, fill=mix(BEIGE, 0.6))
        elif i == fi:
            d.pieslice(box, ang, ang + span, fill=mix(TRACK, 1))
            if sweep > 0:
                d.pieslice(box, ang, ang + span * sweep, fill=GOLD)
        else:
            d.pieslice(box, ang, ang + span, fill=mix(TRACK, 1))
        ang += span
    d.ellipse([cx - hole, cy - hole, cx + hole, cy + hole], fill=BG)
    a = ease((t - 0.2) / 0.45)
    tx = 1060 if right(spec) else 1240
    dw = (W - ZONE - 20 - tx) if right(spec) else W - tx - 80   # the detail line reaches below the square's top
    if spec.get("label"):
        d.text((tx, 300), spec["label"].upper(), font=font(POPPINS, 32), fill=mix(TAUPE, a))
    cur = sl[fi]
    d.text((tx, 350), f'{cur["value"]:g}%', font=font(POPPINS, 170), fill=mix(WHITE, a))
    d.text((tx, 560), cur.get("title", cur.get("label", "")), font=fit(d, cur.get("title", ""), POPPINS, 64, W - tx - 80), fill=mix(WHITE, a))
    if cur.get("detail"):
        d.text((tx, 650), cur["detail"], font=fit(d, cur["detail"], LORA, 42, dw), fill=mix(CREAM, a))
    if spec.get("note"):
        d.text((120 if right(spec) else tx, H - 110), spec["note"], font=font(POPPINS, 26), fill=TAUPE)
    return d.img


_WORLD = None


def world():
    """Country outlines (lon/lat rings) by name, decoded once from the bundled TopoJSON."""
    global _WORLD
    if _WORLD is None:
        topo = json.loads((Path(__file__).resolve().parent / "data" / "countries-50m.json").read_text())
        (sx, sy), (tx, ty) = topo["transform"]["scale"], topo["transform"]["translate"]
        arcs = []
        for arc in topo["arcs"]:
            x = y = 0
            pts = []
            for dx, dy in arc:
                x += dx
                y += dy
                pts.append((x * sx + tx, y * sy + ty))
            arcs.append(pts)

        def ring(idx):
            pts = []
            for i in idx:
                a = arcs[i] if i >= 0 else arcs[~i][::-1]
                pts.extend(a if not pts else a[1:])
            return pts
        _WORLD = {}
        for g in topo["objects"]["countries"]["geometries"]:
            polys = [g["arcs"]] if g["type"] == "Polygon" else g.get("arcs", []) if g["type"] == "MultiPolygon" else []
            rings = [ring(p[0]) for p in polys if p]                        # outer rings only
            # A ring that crosses the date line (eastern Russia) would be drawn across the whole map: keep its
            # western-hemisphere points east of 180° instead.
            rings = [[(x + 360 if x < 0 else x, y) for x, y in r] if max(x for x, _ in r) - min(x for x, _ in r) > 300
                     else r for r in rings]
            _WORLD[g["properties"]["name"]] = [
                ((min(x for x, _ in r), min(y for _, y in r), max(x for x, _ in r), max(y for _, y in r)), r)
                for r in rings if len(r) >= 3]
    return _WORLD


def map_frame(spec, t):
    """World map that eases from the whole world to `view` [lon0, lat0, lon1, lat1]; `countries` fade to gold,
    `also` (optional) to beige. Title and detail bottom-left."""
    d = Canvas()
    anim = float(spec.get("anim", 1.4))
    z = ease(t / anim)
    w0 = (-170.0, -58.0, 190.0, 84.0)
    v = spec.get("view") or w0
    # The map fills the frame above the title strip; widen the target view to that shape around its centre.
    ah = H - (260 if spec.get("title") else 0)
    aspect = W / ah * 0.82                                # 0.82 ≈ cos(latitude): mid-latitudes not stretched
    cxv, cyv = (v[0] + v[2]) / 2, (v[1] + v[3]) / 2
    wv, hv = v[2] - v[0], v[3] - v[1]
    if wv / hv < aspect:
        wv = hv * aspect
    else:
        hv = wv / aspect
    tgt = (cxv - wv / 2, cyv - hv / 2, cxv + wv / 2, cyv + hv / 2)
    vb = [w0[i] + (tgt[i] - w0[i]) * z for i in range(4)]
    proj = lambda lon, lat: ((lon - vb[0]) / (vb[2] - vb[0]) * W, (vb[3] - lat) / (vb[3] - vb[1]) * ah)
    hi, also = set(spec.get("countries", [])), set(spec.get("also", []))
    weights = spec.get("weights", {})
    top = max(weights.values()) if weights else 1
    c = ease((t - anim * 0.5) / 0.6)
    for name, rings in world().items():
        if name in weights:                               # share of an index: the bigger, the more gold
            fill = mix(GOLD, (0.18 + 0.82 * (weights[name] / top) ** 0.5) * (0.3 + 0.7 * c))
        else:
            fill = mix(GOLD, 0.25 + 0.75 * c) if name in hi else mix(BEIGE, 0.12 + 0.16 * c) if name in also else TRACK
        for (lo0, la0, lo1, la1), r in rings:
            if lo1 < vb[0] or lo0 > vb[2] or la1 < vb[1] or la0 > vb[3]:
                continue                                  # off screen
            (bx0, by0), (bx1, by1) = proj(lo0, la1), proj(lo1, la0)
            if bx1 - bx0 < 1.5 and by1 - by0 < 1.5:
                continue                                  # smaller than a pixel or so
            pts, last = [], None
            for lon, lat in r:                            # drop points closer than ~1 px to the previous one
                q = proj(lon, lat)
                if last is None or abs(q[0] - last[0]) + abs(q[1] - last[1]) > 1.0:
                    pts.append(q)
                    last = q
            if len(pts) < 3:
                continue
            big = bx1 - bx0 > 25 or by1 - by0 > 25
            d.polygon(pts, fill=fill, outline=BG if big else None, width=1)
    # A route drawn after the countries light up: a cream arc through the given points.
    route = spec.get("route")
    if route and len(route) >= 2:
        g = ease((t - anim) / 1.2)
        pts = []
        for (lo0, la0), (lo1, la1) in zip(route, route[1:]):
            (x0_, y0_), (x1_, y1_) = proj(lo0, la0), proj(lo1, la1)
            mx, my = (x0_ + x1_) / 2, (y0_ + y1_) / 2 - 0.22 * abs(x1_ - x0_)
            pts += [((1 - u) ** 2 * x0_ + 2 * (1 - u) * u * mx + u * u * x1_,
                     (1 - u) ** 2 * y0_ + 2 * (1 - u) * u * my + u * u * y1_) for u in [i / 60 for i in range(61)]]
        shown = pts[:max(2, round(len(pts) * g))] if g > 0 else []
        if len(shown) > 1:
            d.line(shown, fill=CREAM, width=5, joint="curve")
            ex, ey = shown[-1]
            d.ellipse([ex - 10, ey - 10, ex + 10, ey + 10], fill=CREAM)
        if g > 0:
            sx, sy = pts[0]
            d.ellipse([sx - 10, sy - 10, sx + 10, sy + 10], fill=CREAM)
    a = ease((t - anim) / 0.45)
    lf = font(POPPINS, 30)
    for text, lon, lat in spec.get("labels", []):         # small labels on the map, e.g. "US 72.77%"
        x, y = proj(lon, lat)
        tw = d.textlength(text, font=lf)
        d.rect([x - tw / 2 - 14, y - 22, x + tw / 2 + 14, y + 26], fill=mix(BG, 0.85 * a))
        d.text((x - tw / 2, y - 20), text, font=lf, fill=mix(WHITE, a))
    tx = 120 if right(spec) else SAFE_X + 40
    if spec.get("title"):
        d.rect([0, H - 260, W, H], fill=mix(BG, 1))
        d.text((tx, H - 230), spec["title"], font=font(POPPINS, 72), fill=mix(WHITE, a))
    if spec.get("detail"):
        d.text((tx, H - 135), spec["detail"], font=font(LORA, 42), fill=mix(CREAM, a))
    if spec.get("note"):
        note_at(d, spec, font(POPPINS, 26))
    return d.img


def wrap(d, text, f, max_w):
    lines, cur = [], ""
    for word in text.split():
        trial = (cur + " " + word).strip()
        if cur and d.textlength(trial, font=f) > max_w:
            lines.append(cur)
            cur = word
        else:
            cur = trial
    return lines + ([cur] if cur else [])


def masked_text(d, xy, text, f, fill, top, bottom):
    """Text drawn at xy but only between y = top and y = bottom (layout units): a word rising from below `bottom`
    comes up from behind the line, like a mask reveal."""
    x, y = xy
    tw = int(d.textlength(text, font=f) * S) + 8 * S
    hh = int((bottom - top) * S)
    if hh <= 0:
        return
    tmp = Image.new("RGBA", (tw, hh), (0, 0, 0, 0))
    ImageDraw.Draw(tmp).text((0, (y - top) * S), text, font=f, fill=fill)
    d.img.paste(tmp, (int(x * S), int(top * S)), tmp)


def label_at(d, x, y, text, t, t0=0.0):
    """A small taupe label: a short rule draws in, then the words slide in after it."""
    lp = ease((t - t0) / 0.35)
    d.rect([x, y + 17, x + 36 * lp, y + 20], fill=mix(TAUPE, 1))
    p = ease((t - t0 - 0.12) / 0.45)
    d.text((x + 52 - (1 - p) * 18, y), text.upper(), font=font(POPPINS, 30), fill=mix(TAUPE, p))


def slide_frame(spec, t):
    """A phrase on its own screen, beside the speaker's box: small label (taupe), the headline in white with an
    optional `gold` word or phrase (the one focus), an optional line in Lora italic cream. Motion: the label's rule
    draws and its words slide in; the headline's words rise from behind their line one after another ("reveal":
    "words") or line by line; a gold underline draws under the gold phrase once it is there; the sub rises last."""
    d = Canvas()
    x, max_w = (200, W - ZONE - 200 - 60) if right(spec) else (SAFE_X + 120, W - SAFE_X - 240)
    size = int(spec.get("size", 96))
    hf = font(POPPINS, size)
    lines = wrap(d, spec["headline"], hf, max_w)
    lh = size * 1.18
    total = lh * len(lines) + (90 if spec.get("sub") else 0) + (70 if spec.get("label") else 0)
    y = (H - total) / 2 - 40
    t0 = 0.0
    if spec.get("label"):
        label_at(d, x, y, spec["label"], t)
        y += 70
        t0 = 0.15
    gold = spec.get("gold", "")
    by_word = spec.get("reveal") == "words"
    n = sum(len(line.split()) for line in lines) if by_word else len(lines)
    dt = min(0.09, 0.8 / max(1, n)) if by_word else 0.12
    i, g_box, done = 0, None, t0
    for line in lines:
        pre, g, post = line.partition(gold) if gold and gold in line else (line, "", "")
        cx_ = x
        top, bottom = y - size * 0.1, y + size * 1.42        # room for descenders
        for part, col in ((pre, WHITE), (g, GOLD), (post, WHITE)):
            chunks = part.split(" ") if by_word else [part]
            for c in chunks:
                if c:
                    st = t0 + i * dt
                    b = ease((t - st) / 0.42)
                    masked_text(d, (cx_, y + (1 - b) * lh * 0.85), c, hf, mix(col, b), top, bottom)
                    if col == GOLD:
                        x1 = cx_ + d.textlength(c, font=hf)
                        g_box = (g_box[0] if g_box else cx_, x1, y + size * 1.3)
                    done = max(done, st + 0.42)
                    if by_word:
                        i += 1
                cx_ += d.textlength(c + (" " if by_word else ""), font=hf)
            if by_word:
                cx_ -= d.textlength(" ", font=hf)
        if not by_word:
            i += 1
        y += lh
    if g_box:                                             # the underline belongs to the gold phrase: one focus
        up = ease((t - done) / 0.4)
        if up > 0:
            d.rect([g_box[0], g_box[2], g_box[0] + (g_box[1] - g_box[0]) * up, g_box[2] + 5], fill=mix(GOLD, 1))
    if spec.get("sub"):
        b = ease((t - done + 0.1) / 0.45)
        d.text((x, y + 20 + (1 - b) * 16), spec["sub"], font=fit(d, spec["sub"], LORA, 48, max_w), fill=mix(CREAM, b))
    if spec.get("note"):
        note_at(d, spec, font(POPPINS, 26))
    return d.img


def blend(c1, c2, p):
    """A colour between c1 and c2 (hex), as a hex string."""
    a, b = c1.lstrip("#"), c2.lstrip("#")
    return "#" + "".join(f"{round(int(a[k:k + 2], 16) + (int(b[k:k + 2], 16) - int(a[k:k + 2], 16)) * max(0.0, min(1.0, p))):02x}"
                         for k in (0, 2, 4))


def list_frame(spec, t):
    """Items one under another, beside the speaker's box, appearing one by one (`step` s apart, or at the times in
    `at`). The first `start` items are already there (a list built over several clips), `show` is how many there
    are at the end. Each new item slides in from the left as it rises from behind its row; it takes the gold (the
    one focus) from the item before, which turns beige as it arrives. `numbered` puts 01, 02, … in taupe before
    them. The rows keep their places whatever `show` is, so consecutive clips continue the same list. `focus` (an
    index, or -1 for none) puts the gold on that item instead; with `start` = `show` the list is just there, so a
    run of clips can move the gold down a list already on screen."""
    d = Canvas()
    items = spec["items"]
    n, show, start = len(items), int(spec.get("show", len(spec["items"]))), int(spec.get("start", 0))
    step, size = float(spec.get("step", 0.5)), int(spec.get("size", 64))
    x, max_w = (200, W - ZONE - 200 - 60) if right(spec) else (SAFE_X + 120, W - SAFE_X - 240)
    lh = size * 1.7
    y = (H - lh * n - (70 if spec.get("label") else 0)) / 2 - 20
    if spec.get("label"):
        if start:
            label_at(d, x, y, spec["label"], 10.0)
        else:
            label_at(d, x, y, spec["label"], t)
        y += 70
    at = spec.get("at")
    appear = lambda i: -10.0 if i < start else float(at[i - start]) if at else (i - start) * step
    tx = x + (size * 1.6 if spec.get("numbered") else 0)
    for i, item in enumerate(items[:show]):
        b = ease((t - appear(i)) / 0.45)
        slide = (1 - b) * 46
        # gold while it is the newest: it comes in gold and hands the gold on when the next one comes in
        nxt = ease((t - appear(i + 1)) / 0.35) if i + 1 < show else 0.0
        col = blend(BEIGE, GOLD, 1 - nxt) if i >= start - 1 else BEIGE
        if i == start - 1 and start:                      # the previous clip's newest item: still gold until handed on
            col = blend(GOLD, BEIGE, ease((t - appear(start)) / 0.35))
        if "focus" in spec:                               # a fixed focus instead (-1: none): it turns gold as it starts
            col = blend(BEIGE, GOLD, ease(t / 0.4)) if i == spec["focus"] else BEIGE
        ry = y + i * lh
        top, bottom = ry - size * 0.15, ry + lh * 0.9
        if spec.get("numbered"):
            masked_text(d, (x, ry + size * 0.28 + (1 - b) * lh * 0.6), f"{i + 1:02d}", font(POPPINS, int(size * 0.6)),
                        mix(TAUPE, b), top, bottom)
        masked_text(d, (tx - slide, ry + (1 - b) * lh * 0.6), item, fit(d, item, POPPINS, size, max_w - (tx - x)),
                    mix(col, b), top, bottom)
    if spec.get("note"):
        note_at(d, spec, font(POPPINS, 26))
    return d.img


def clock_frame(spec, rows, t):
    """A clock whose gold second hand ticks once a second, beside a month counter running through the CSV rows
    from `from` to `to` over the animation: time passing, slowly."""
    import math
    d = Canvas()
    anim = float(spec.get("anim", 6.0))
    cx, cy, r = (640 if right(spec) else 840), 470, 250
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=mix(TRACK, 1))
    d.ellipse([cx - r + 14, cy - r + 14, cx + r - 14, cy + r - 14], fill=BG)
    for i in range(60):
        ang = math.radians(i * 6 - 90)
        r0 = r - (52 if i % 5 == 0 else 34)
        d.line([(cx + r0 * math.cos(ang), cy + r0 * math.sin(ang)),
                (cx + (r - 26) * math.cos(ang), cy + (r - 26) * math.sin(ang))],
               fill=BEIGE if i % 5 == 0 else TAUPE, width=5 if i % 5 == 0 else 2)
    sec = math.floor(t)                                   # a tick each second
    mins = t / 60 * 4                                     # the minute hand creeps
    for ang_deg, ln, wd, col in ((mins * 6 - 90 + 60, r * 0.55, 10, WHITE), (sec * 6 * 5 - 90, r * 0.8, 5, GOLD)):
        ang = math.radians(ang_deg)
        d.line([(cx, cy), (cx + ln * math.cos(ang), cy + ln * math.sin(ang))], fill=col, width=wd)
    d.ellipse([cx - 14, cy - 14, cx + 14, cy + 14], fill=GOLD)
    labels = [x[0] for x in rows]
    i0 = labels.index(spec["from"]) if spec.get("from") else 0
    i1 = labels.index(spec["to"]) if spec.get("to") else len(rows) - 1
    k = i0 + round((i1 - i0) * min(1.0, t / anim))
    tx = 1060 if right(spec) else 1220
    if spec.get("label"):
        d.text((tx, 300), spec["label"].upper(), font=font(POPPINS, 30), fill=TAUPE)
    d.text((tx, 350), labels[k], font=font(POPPINS, 104), fill=WHITE)
    if spec.get("sub"):
        d.text((tx, 500), spec["sub"], font=fit(d, spec["sub"], LORA, 50, W - tx - 80), fill=CREAM)
    return d.img


def clip_key(spec, data_bytes):
    return hashlib.sha1(json.dumps([spec, VERSION, W, H, FPS], sort_keys=True).encode() + data_bytes).hexdigest()[:12]


def render_clip(spec, out, rows=None):
    hold = float(spec.get("hold", 12))
    steps = (max(map(float, spec["at"])) if spec.get("at") else
             (int(spec.get("show", len(spec.get("items", [])))) - int(spec.get("start", 0)) - 1) * float(spec.get("step", 0.5)))
    anim = float(spec.get("anim", 1.4 if spec["type"] == "map" else 6.0 if spec["type"] == "clock"
                         else max(ANIM_S, steps + 0.6) if spec["type"] == "list" else ANIM_S))
    marks = 0.55 + 0.3 * (len(spec["marks"]) - 1) if spec.get("marks") else 0.0   # chart rings come after the line
    n = round((anim + max(marks, 1.8 if spec.get("route") else 0.6)) * FPS)   # a map's route draws after the countries
    draw = lambda t: frame_at(spec, rows, t)
    if spec.get("static"):                     # already on screen from the line before: no animation, just hold
        frame = draw(anim + 1.0)
        draw, n = (lambda t: frame), 1
    tmp = out.with_suffix(".tmp.mp4")
    p = subprocess.Popen(["ffmpeg", "-hide_banner", "-nostdin", "-y", "-loglevel", "error",
                          "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W * S}x{H * S}", "-r", str(FPS), "-i", "-",
                          "-vf", f"tpad=stop_mode=clone:stop_duration={hold:.2f},format=yuv420p",
                          "-c:v", "libx264", "-preset", "veryfast", "-tune", "stillimage", "-crf", "16",
                          "-r", str(FPS), str(tmp)],
                         stdin=subprocess.PIPE)
    try:
        for i in range(n):
            p.stdin.write(draw(i / FPS).tobytes())
        p.stdin.close()
        if p.wait() != 0:
            raise GraphicsError(f"ffmpeg failed on {out.name}")
        tmp.replace(out)
    finally:
        if p.poll() is None:
            p.kill()
        tmp.unlink(missing_ok=True)


KINDS = ("stat", "chart", "bars", "donut", "map", "slide", "clock", "list")


def frame_at(spec, rows, t):
    k = spec["type"]
    if k == "chart":
        return chart_frame(spec, rows, t)
    if k == "bars":
        return bars_frame(spec, rows, t)
    if k == "donut":
        return donut_frame(spec, t)
    if k == "map":
        return map_frame(spec, t)
    if k == "slide":
        return slide_frame(spec, t)
    if k == "clock":
        return clock_frame(spec, rows, t)
    if k == "list":
        return list_frame(spec, t)
    return stat_frame(spec, t)


def episode_corner(d):
    """Which bottom corner the episode's style puts the speaker's square in ("left" when unsure)."""
    ep = Path(d) / "episode.json"
    if not ep.exists():
        return "left"
    import style as styles
    try:
        return styles.resolve(json.loads(ep.read_text()).get("style"))["pip"]["corner"]
    except styles.StyleError:
        return "left"


def build(episode_dir, log=print, force=False):
    """Render every clip in graphics.json that is missing or out of date. Returns the clip names."""
    d = Path(episode_dir)
    gfile = d / "graphics.json"
    if not gfile.exists():
        raise GraphicsError(f"{gfile} not found")
    spec = json.loads(gfile.read_text(encoding="utf8"))
    corner = episode_corner(d)
    (d / "broll").mkdir(exist_ok=True)
    cache = d / "build" / "graphics.json"
    keys = json.loads(cache.read_text()) if cache.exists() else {}
    names = []
    for name, c in spec.get("clips", {}).items():
        if c.get("type") not in KINDS:
            raise GraphicsError(f"{name}: type must be one of {', '.join(KINDS)}")
        rows, data = None, b""
        if c["type"] in ("chart", "bars", "clock"):
            src = d / c["data"]
            if not src.exists():
                raise GraphicsError(f"{name}: data file {c['data']} not found")
            data = src.read_bytes()
            rows = read_csv(src, c.get("x", "month"), c.get("y", "total"))
            labels = [r[0] for r in rows]
            for k in ("from", "to"):
                if c.get(k) and c[k] not in labels:
                    raise GraphicsError(f"{name}: '{c[k]}' is not a row of {c['data']}")
            for m in list(c.get("marks", [])) + list(c.get("window", [])):
                if m not in labels:
                    raise GraphicsError(f"{name}: '{m}' is not a row of {c['data']}")
            if c.get("window") and not (len(c["window"]) == 2 and labels.index(c["window"][0]) < labels.index(c["window"][1])):
                raise GraphicsError(f"{name}: 'window' needs two rows, the earlier first")
        elif c["type"] == "slide" and not c.get("headline"):
            raise GraphicsError(f"{name}: a slide needs a 'headline'")
        elif c["type"] == "list" and not (c.get("items") and 0 <= c.get("start", 0) <= c.get("show", len(c["items"])) <= len(c["items"])
                                          and (c.get("start", 0) < c.get("show", len(c["items"])) or "focus" in c)):
            raise GraphicsError(f"{name}: a list needs 'items', and 0 ≤ start < show ≤ the number of items (start = show only with a 'focus')")
        elif c["type"] == "list" and c.get("at") and len(c["at"]) != c.get("show", len(c["items"])) - c.get("start", 0):
            raise GraphicsError(f"{name}: 'at' needs one time per new item (show − start)")
        elif c["type"] == "stat" and not c.get("value"):
            raise GraphicsError(f"{name}: a stat needs a 'value'")
        elif c["type"] == "donut" and not (c.get("slices") and 0 <= c.get("focus", 0) < len(c["slices"])):
            raise GraphicsError(f"{name}: a donut needs 'slices' and a 'focus' index into them")
        elif c["type"] == "map":
            unknown = [n for n in c.get("countries", []) + c.get("also", []) + list(c.get("weights", {})) if n not in world()]
            if unknown:
                raise GraphicsError(f"{name}: unknown country name(s) {unknown} (names as in data/countries-50m.json)")
        if corner == "right":                               # part of the spec, so the clip is redrawn if it changes
            c = dict(c, _corner="right")
        out = d / "broll" / f"{name}.mp4"
        key = clip_key(c, data)
        if out.exists() and keys.get(name) == key and not force:
            log(f"  {name}.mp4: up to date")
        else:
            log(f"  {name}.mp4: {c['type']}")
            render_clip(c, out, rows)
            keys[name] = key
            cache.parent.mkdir(parents=True, exist_ok=True)
            cache.write_text(json.dumps(keys, indent=2))     # saved after each clip: an interrupted run resumes
        names.append(name)
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(keys, indent=2))
    return names


def still(spec, t=3.0, rows=None):
    """One frame of a clip spec, for checks."""
    return frame_at(spec, rows, t)
