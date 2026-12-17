"""Long-form render: camera files + kept intervals → one graded, cleaned 16:9 video with chapters and captions.

Per camera file, one ffmpeg pass (cached by content + cuts + style): constant 30 fps → keep the intervals (video
and audio cut at the same frame boundaries, so they never drift) → HDR→SDR if needed → 16:9 → framing per stretch
(punch-ins: zoompan toward the face position, full source resolution, so a 4K source stays sharp) → warm grade → sharpen;
voice chain on the audio. Then the parts are joined without re-encoding the video, and loudness is set once for
the whole episode (measured, then the exact gain plus a peak limiter: −14 LUFS for YouTube), with chapters embedded.

Filters mirror template/scripts/lib/media.mjs (voice chain, tone map, grade, sharpen) so reels and episodes look
and sound the same. Change both together.
"""
import hashlib
import json
import os
import shutil
import subprocess
from pathlib import Path

FPS = 30
TARGET_LUFS = -14.0
CHAIN_VERSION = 10   # bump when the filters change, so cached parts are rebuilt
FONTS = Path(__file__).resolve().parents[1] / "fonts"
# TrueType copies of the bundled fonts (converted from the woff2 files, same OFL licence): every ffmpeg build
# reads .ttf, not every build reads .woff2.
FONT_LABEL = FONTS / "poppins-latin-600-normal.ttf"        # Poppins 600: labels, lower thirds
FONT_ACCENT = FONTS / "lora-latin-500-italic.ttf"          # Lora italic: chapter titles (the one accent)
# Brand tokens (template/brand.css), as ffmpeg colours.
BG, GOLD, CREAM, WHITE, TAUPE = "0x0F2E2B", "0xC6A15B", "0xF5F0E8", "0xF5F0E8", "0x9FB3AC"
FADE = 0.35
PRE_S = 2 / 30          # a cutaway clip starts this early (under the previous picture) so it is there on its frame
XFADE_S = 0.25          # back-to-back cutaways dissolve over this long
QUALITY = {
    "draft": {"size": (1280, 720), "preset": "veryfast", "crf": "26"},
    "final": {"size": (1920, 1080), "preset": "medium", "crf": "18"},
    "1440": {"size": (2560, 1440), "preset": "medium", "crf": "18"},   # YouTube gives 1440p uploads its better codec
    "4k": {"size": (3840, 2160), "preset": "medium", "crf": "18"},
}
VOICE_PRE = ",".join([
    "aformat=channel_layouts=mono", "highpass=f=85", "afftdn=nf=-25:nr=12",
    "equalizer=f=160:t=q:w=1:g=2", "equalizer=f=3500:t=q:w=1:g=3", "equalizer=f=9000:t=q:w=1:g=1.5",
    "acompressor=threshold=0.1:ratio=3:attack=8:release=120:makeup=1.6",
])
GRADE_WARM = "colorbalance=rs=0.04:gs=0.01:bs=-0.04:rm=0.03:bm=-0.03,eq=saturation=1.06:contrast=1.03"
SHARPEN = "unsharp=5:5:0.45:5:5:0"
GRAIN = "noise=alls=3:allf=u"   # still (not per-frame) uniform grain, about 1 % (17 Dec 2026, emerald brand)
# Long form only (style "grade": "cinematic"): on top of the warm grade, a gentle S-curve with lifted blacks and
# softened highlights, a soft vignette and fine moving grain. Camera footage only; graphics keep their brand colours.
CINEMATIC = ",".join(["curves=all='0/0.035 0.25/0.23 0.5/0.5 0.75/0.77 1/0.965'", "vignette=angle=PI/5",
                      "noise=c0s=5:c0f=t"])
# Style "skin": "smooth": a light smoothing of flat, low-contrast areas (skin), edges and features kept. A classic
# filter, not an AI retouch. Applied to the camera only.
SKIN_SMOOTH = "smartblur=lr=1.8:ls=0.6:lt=6"
# "bright": a midtone lift (exposure on the face; black and white points and colour balance unchanged). Mirrors media.mjs.
SKIN_BRIGHT = "curves=all='0/0 0.5/0.56 1/1'"
SKIN_GRAIN = "noise=c0s=3:c0f=t:all_seed=1897"


def camera_fix(cam):
    """Style "camera": one recording's correction before the grade (white balance gains, a midtone lift,
    saturation), so the house grade and skin land on a neutral picture. None: no filter."""
    if not cam:
        return None
    r, g, b = cam.get("balance", [1, 1, 1])
    lift, sat = cam.get("lift", 0), cam.get("saturation", 1)
    out = [f"colorchannelmixer=rr={r}:gg={g}:bb={b}" if (r, g, b) != (1, 1, 1) else None,
           f"curves=all='0/0 0.35/{0.35 + lift:.3f} 1/1'" if lift else None,
           f"eq=saturation={sat}" if sat != 1 else None]
    return ",".join(x for x in out if x) or None


def face_in_frame(face, zoom, center):
    """The face position (x, y, height as fractions of the 16:9 source) in the picture after a zoom toward center:
    the zoompan window is 1/zoom the size, its corner at (1 - 1/zoom) × center."""
    fx, fy, fh = face
    cx, cy = center
    return (zoom * fx - (zoom - 1) * cx, zoom * fy - (zoom - 1) * cy, fh * zoom)


def skin_studio(w, h, p="sk"):
    """"studio": the midtone lift's partner, mirrors skinStudio() in media.mjs. Smoothing on skin only (a mask from
    fixed skin-tone chroma ranges), at 75 % so pores stay, chroma blotches evened, a faint highlight glow. Fixed
    filters, nothing generated: not an AI retouch."""
    mw, mh = round(w / 8) * 2, round(h / 8) * 2
    m = "clip(1.5-hypot((cb(X,Y)-111)/10,(cr(X,Y)-151)/11),0,1)*clip((lum(X,Y)-60)/30,0,1)*190"
    return "".join([
        f"format=yuv444p,split=3[{p}a][{p}b][{p}c]",
        f";[{p}b]smartblur=lr=4:ls=0.9:lt=12:cr=5:cs=1:ct=30[{p}s]",
        f";[{p}c]scale={mw}:{mh}:flags=area,geq=lum='{m}':cb='{m}':cr='{m}',gblur=sigma=2,scale={w}:{h}:flags=bilinear[{p}k]",
        f";[{p}a][{p}s][{p}k]maskedmerge,split[{p}g][{p}h]",
        f";[{p}h]scale={mw}:{mh}:flags=area,lutyuv=y='clip((val-150)*2.5,0,255)':u=128:v=128,gblur=sigma=8,scale={w}:{h}:flags=bilinear[{p}l]",
        f";[{p}g][{p}l]blend=c0_mode=screen:c0_opacity=0.12",
    ])


def skin_filters(skin, w, h):
    """Skin filters before and after the sharpening, as media.mjs skinFilters()."""
    if skin == "studio":
        return [SKIN_BRIGHT, skin_studio(w, h)], [SKIN_GRAIN]
    return [SKIN_BRIGHT if "bright" in skin else None, SKIN_SMOOTH if "smooth" in skin else None], []


# The speaker's square in "> layout: pip": style "pip" (style.py). The default is the bottom-left square with a
# taupe border that talk-01 was made with.
PIP = {"corner": "left", "size": 0.30, "aspect": 1.0, "margin": 48, "radius": 0, "border": 3, "border_color": "taupe",
       "border_opacity": 1.0, "move_s": 0.0, "full_every_s": 0, "end_clear_s": 0}
PIP_KEY_V1 = {"size": 0.30, "margin": 48, "border": 3}   # cache key of parts made with the default square
COLOURS = {"cream": CREAM, "taupe": TAUPE, "beige": "0x9FB3AC", "white": WHITE}


def find_face(src, times, info):
    """Where the speaker's face is, as fractions of the 16:9 frame: (x, y, height), the median over a few frames
    at the given source times (OpenCV's bundled face detector). None if no face is found."""
    import cv2
    cas = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
    import numpy as np
    found = []
    for t in times:
        # ffmpeg seeks by keyframe index (fast); OpenCV would decode a 4K take from the start for each frame.
        r = subprocess.run(["ffmpeg", "-hide_banner", "-nostdin", "-loglevel", "error", "-ss", f"{t:.3f}", "-i", str(src),
                            "-frames:v", "1", "-f", "image2pipe", "-vcodec", "png", "-"], capture_output=True)
        fr = cv2.imdecode(np.frombuffer(r.stdout, np.uint8), cv2.IMREAD_COLOR) if r.returncode == 0 and r.stdout else None
        if fr is None:
            continue
        H, W = fr.shape[:2]
        sc = 640 / W
        g = cv2.cvtColor(cv2.resize(fr, (640, round(H * sc))), cv2.COLOR_BGR2GRAY)
        faces = cas.detectMultiScale(g, 1.1, 6, minSize=(40, 40))
        if len(faces):
            x, y, fw, fh = max(faces, key=lambda f: f[2] * f[3])
            # into the padded 16:9 frame
            PW, PH = max(W, round(H * 16 / 9)), max(H, round(W * 9 / 16))
            ox, oy = (PW - W) / 2, (PH - H) / 2
            found.append((((x + fw / 2) / sc + ox) / PW, ((y + fh / 2) / sc + oy) / PH, (fh / sc) / PH))
    if not found:
        return None
    med = lambda i: sorted(f[i] for f in found)[len(found) // 2]
    return med(0), med(1), med(2)


def portrait_mask(path, w, h, face):
    """A soft mask (white = sharp) around a seated speaker: head (with hair), neck, shoulders and body, placed on
    the detected face. Used for a light portrait-style background blur; not a precise cut-out."""
    from PIL import Image, ImageDraw, ImageFilter
    m = Image.new("L", (w, h), 0)
    d = ImageDraw.Draw(m)
    fx, fy, fh = face[0] * w, face[1] * h, face[2] * h
    hw, hh = 0.95 * fh, 1.05 * fh                    # head with hair, around the detected face box
    d.ellipse([fx - hw, fy - hh * 1.15, fx + hw, fy + hh], fill=255)
    d.rectangle([fx - 0.45 * fh, fy + 0.5 * hh, fx + 0.45 * fh, fy + 1.6 * hh], fill=255)   # neck
    d.ellipse([fx - 2.6 * fh, fy + 1.2 * hh, fx + 2.6 * fh, fy + 1.2 * hh + 6 * fh], fill=255)   # shoulders, body
    m = m.filter(ImageFilter.GaussianBlur(0.02 * h))
    m.save(path)
HDR = {"arib-std-b67", "smpte2084"}


class RenderError(Exception):
    pass


def run(args, capture=False):
    r = subprocess.run(args, capture_output=True, text=True)
    if r.returncode != 0:
        tail = "\n".join((r.stderr or "").strip().splitlines()[-12:])
        raise RenderError(f"{args[0]} failed:\n{tail}")
    return r


def ffmpeg(*args):
    return run(["ffmpeg", "-hide_banner", "-nostdin", "-y", "-loglevel", "error", *args])


def probe(path):
    j = json.loads(run(["ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)]).stdout)
    v = next((s for s in j["streams"] if s["codec_type"] == "video"), None)
    a = next((s for s in j["streams"] if s["codec_type"] == "audio"), None)
    return {"duration": float(j["format"].get("duration") or 0), "video": v, "audio": a,
            "transfer": (v or {}).get("color_transfer", "")}


def tonemap(transfer):
    if transfer not in HDR:
        return None
    return ",".join([f"zscale=tin={transfer}:pin=bt2020:min=bt2020nc:t=linear:npl=100", "format=gbrpf32le",
                     "zscale=p=bt709", "tonemap=tonemap=hable:desat=0", "zscale=t=bt709:m=bt709:r=tv", "format=yuv420p"])


def keep_expr(spans, shift=0.0):
    """select/aselect expression for half-open [a, b) intervals. Video is shifted by half a frame so frame
    boundaries fall cleanly inside it; the result is exactly (b − a) × fps frames and (b − a) × rate samples."""
    return "+".join(f"gte(t,{a - shift:.4f})*lt(t,{b - shift:.4f})" for a, b in spans)


def zoom_expr(spans, zooms, push=None):
    """zoompan z for the kept stretches of one part: wide everywhere, plus each stretch's extra zoom on its frames,
    plus a slow linear push on stretches longer than push["after_s"] (to push["zoom"]× their framing).
    A sum of between() terms (no nesting), like the cut selection, so hundreds of cuts stay one expression."""
    base = min(zooms) if zooms else 1.0
    terms, f = [], 0
    for (a, b), z in zip(spans, zooms):
        n = round((b - a) * FPS)
        if z != base:
            terms.append(f"{z - base:.4f}*between(in,{f},{f + n - 1})")
        if push and push.get("after_s") and push.get("zoom", 1) > 1 and b - a >= push["after_s"] and n > 1:
            terms.append(f"{z * (push['zoom'] - 1):.5f}*(in-{f})/{n - 1}*between(in,{f},{f + n - 1})")
        f += n
    return f"{base:.4f}" + "".join("+" + t for t in terms)


def fade_alpha(a, d):
    return f"if(lt(t,{a + FADE:.3f}),(t-{a:.3f})/{FADE},if(gt(t,{a + d - FADE:.3f}),({a + d:.3f}-t)/{FADE},1))"


def in_spans(t, spans):
    return any(a - 1e-6 <= t < b for a, b in spans)


def pip_box(w, h, q=None):
    """The speaker's box in output pixels: (picture width, picture height, margin, border width, x and y of its
    outer top-left). pip.size is its height as a share of the frame; pip.aspect its width / height (1 = square)."""
    q = q or PIP
    k = h / 1080
    ph, m = round(q["size"] * h / 2) * 2, round(q["margin"] * k)
    pw = round(ph * q.get("aspect", 1.0) / 2) * 2
    b = max(1, round(q["border"] * k)) if q["border"] > 0 else 0
    x = m if q["corner"] == "left" else w - pw - 2 * b - m
    return pw, ph, m, b, x, h - ph - 2 * b - m


def square_spans(ov):
    """When the square is on screen in one part: [(a, b, shrinks_in, grows_out)]. The graphics stretches ("pip")
    without the "> layout: graphic" ones ("hide"); the flags come from "moves" (style pip.move_s)."""
    spans = []
    for x, y in ov.get("pip", []):
        cur = x
        for hx, hy in sorted(h for h in ov.get("hide", []) if x - 1e-3 <= h[0] < y):
            if hx - cur > 0.05:
                spans.append((cur, hx))
            cur = max(cur, hy)
        if y - cur > 0.05:
            spans.append((cur, y))
    mv = ov.get("moves", [])
    near = lambda t, kind: any(abs(t - mt) < 2e-3 and k == kind for mt, k in mv)
    return [(a, b, near(a, "in"), near(b, "out")) for a, b in spans]


def square_progress(spans, move_s):
    """ffmpeg expressions for the square: (on screen, eased progress). Progress is 0 for the full frame and 1 in
    the corner: inside a span it ramps up over move_s from a shrinking start and down over move_s to a growing
    end, eased like GSAP's power3.inOut. Leaves the eased value in st(1) for the expression that follows."""
    on = "+".join(f"between(t,{a:.3f},{b:.3f})" for a, b, _, _ in spans) or "0"
    terms = []
    for a, b, mi, mo in spans:
        f = f"between(t,{a:.3f},{b:.3f})"
        if move_s and mi:
            f += f"*clip((t-{a:.3f})/{move_s:.3f},0,1)"
        if move_s and mo:
            f += f"*clip(({b:.3f}-t)/{move_s:.3f},0,1)"
        terms.append(f)
    p = "+".join(terms) or "0"
    ease = f"st(0,{p});st(1,if(lt(ld(0),0.5),4*pow(ld(0),3),1-pow(2-2*ld(0),3)/2))"
    return on, ease


def rounded_shape(path, w, h, r, level=255):
    """A rounded rectangle (w×h, corner radius r) in grey `level` on black, as a mask: drawn at 4× and reduced, so
    the edge is smooth."""
    from PIL import Image, ImageDraw
    big = Image.new("L", (4 * w, 4 * h), 0)
    ImageDraw.Draw(big).rounded_rectangle([0, 0, 4 * w - 1, 4 * h - 1], 4 * r, fill=level)
    big.resize((w, h), Image.LANCZOS).save(path)


def square_layer(graph, inputs, src, w, h, q, face, spans, base):
    """Filter steps for the square: the camera picture `src` cut around the face into a rounded square with a
    border plate, shrinking from / growing to the full frame where a span says so. Returns a function that puts
    it over the picture `cur` (after the graphics) and gives the new label.

    Every overlay goes onto a fixed full-frame canvas: ffmpeg refuses a main picture whose size changes from frame
    to frame, so only the overlaid pieces (the scaled picture, the scaled rounded mask) change size during a move.
    The mask is the square's rounded shape scaled with the window, so its corners grow with it during the move."""
    pw, ph, m, b, X, Y = pip_box(w, h, q)
    ow, oh = pw + 2 * b, ph + 2 * b
    asp = pw / ph
    # Two face-heights tall for the square: head and shoulders. A wider box shows a little less height (by the
    # square root of its aspect), so the face keeps about the same size in it.
    crop = min(h, w / asp, max(0.4 * h, 2.0 * face[2] * h / max(1.0, asp) ** 0.5))
    cw = crop * asp
    fxp, fyp = face[0] * w, face[1] * h + 0.1 * crop                 # face a little above the box's centre
    cx0, cy0 = min(max(0.0, fxp - cw / 2), w - cw), min(max(0.0, fyp - crop / 2), h - crop)
    s1 = ph / crop
    on, e = square_progress(spans, q["move_s"])
    lerp = lambda a, z: f"({a}+({z - a})*ld(1))"
    even = lambda x: f"trunc({x}/2)*2"
    size = lambda W_, H_: (f"w='{e};if({on},{even(lerp(w, W_))},2)':h='{e};if({on},{even(lerp(h, H_))},2)':eval=frame")
    r_out = round(q["radius"] * h / 1080)
    r_in = max(0, r_out - b)

    def shape(name, sw, sh, r, level):
        png = Path(f"{base}.{name}.png")
        rounded_shape(png, sw, sh, r, level)
        inputs.extend(["-loop", "1", "-framerate", str(FPS), "-i", str(png)])
        return sum(1 for x in inputs if x == "-i") - 1

    def layer(pic, k, win_w, win_h, x, y, out):
        """`pic` (a full-frame picture) with alpha from shape input k scaled to the window at (x, y)."""
        graph.append(f"color=c=black:s={w}x{h}:r={FPS},format=gray[{out}c]")
        graph.append(f"[{k}:v]format=gray,scale={size(win_w, win_h)}[{out}s]")
        graph.append(f"[{out}c][{out}s]overlay=x='{e};{x}*ld(1)':y='{e};{y}*ld(1)':shortest=1,format=gray[{out}k]")
        graph.append(f"[{pic}][{out}k]alphamerge[{out}]")
    # The face: the picture scaled (full frame → zoomed around the face) on a fixed canvas, then cut to the window.
    graph.append(f"color=c=black:s={w}x{h}:r={FPS},format=yuv420p[sqcv]")
    graph.append(f"[{src}]scale=w='{e};if({on},ceil({w}*{lerp(1, s1)}/2)*2+2,2)':"
                 f"h='{e};if({on},ceil({h}*{lerp(1, s1)}/2)*2+2,2)':eval=frame:flags=bicubic[sqpic]")
    graph.append(f"[sqcv][sqpic]overlay=x='{e};{X + b - s1 * cx0:.2f}*ld(1)':y='{e};{Y + b - s1 * cy0:.2f}*ld(1)'"
                 f":shortest=1,format=yuv420p[sqraw]")
    layer("sqraw", shape(f"sq{pw}x{ph}r{r_in}", pw, ph, r_in, 255), pw, ph, X + b, Y + b, "sqface")
    if b:
        col = COLOURS[q["border_color"]]
        graph.append(f"color=c={col}:s={w}x{h}:r={FPS},format=yuv420p[sqpl]")
        layer("sqpl", shape(f"pl{ow}x{oh}r{r_out}o{q['border_opacity']}", ow, oh, r_out, round(255 * q["border_opacity"])),
              ow, oh, X, Y, "sqplate")
    en = "+".join(f"between(t,{a:.3f},{b_:.3f})" for a, b_, _, _ in spans)

    def put(cur, nxt):
        if b:
            o = nxt()
            graph.append(f"[{cur}][sqplate]overlay=0:0:eof_action=pass:enable='{en}'[{o}]")
            cur = o
        o = nxt()
        graph.append(f"[{cur}][sqface]overlay=0:0:eof_action=pass:enable='{en}'[{o}]")
        return o
    return put


def card_filters(ov, w, h, textdir, q=None):
    """ffmpeg filter steps that put the chapter cards, lower thirds, pop-ups and notes of one part on the picture.
    The words are animated overlays (motion.py: alpha clips drawn at the output size, cached in build/motion/);
    only the chapter card's dark scrim is an ffmpeg colour source. Chapter titles sit in the lower middle (62 %
    down) so the face, higher in the frame, stays visible behind; pop-ups low in the middle; notes top right, or
    centred near the bottom edge with style cards.note_pos "bottom" (below the pop-ups).
    Returns (extra sources, steps applied in order on the picture): ("overlay", source, enable[, x, y])."""
    import motion
    k = h / 1080
    sources, steps = [], []
    cache = Path(textdir).parent.parent / "motion"

    def clip(kind, args, a, d, place):
        path, bw, bh = motion.render(kind, args, d, h, cache)
        esc = str(path).replace("\\", "/")             # quoted below: colons and commas need no escaping
        sources.append(f"movie=filename='{esc}',setpts=PTS-STARTPTS+{a:.3f}/TB")
        x, y = place(bw, bh)
        steps.append(("overlay", len(sources) - 1, f"between(t,{a:.3f},{a + d:.3f})", round(x), round(y)))
    for a, d, num, title in ov.get("chapters", []):
        sources.append(f"color=c={BG}:s={w}x{h}:r={FPS}:d={d:.3f},format=rgba,colorchannelmixer=aa=0.62,"
                       f"fade=t=in:st=0:d={FADE}:alpha=1,fade=t=out:st={max(0, d - FADE):.3f}:d={FADE}:alpha=1,"
                       f"setpts=PTS-STARTPTS+{a:.3f}/TB")
        steps.append(("overlay", len(sources) - 1, f"between(t,{a:.3f},{a + d:.3f})"))
        clip("chapter", [num, title], a, d, lambda bw, bh: ((w - bw) / 2, h * 0.62))
    for a, d, text in ov.get("cards", []):
        x, y = round(96 * k), h - round(250 * k)
        q = q or PIP
        if q["corner"] == "left" and in_spans(a, [s[:2] for s in square_spans(ov)]):   # beside the square, not on it
            pw, _, m, b, _, _ = pip_box(w, h, q)
            x = m + pw + 2 * b + round(40 * k)
        clip("card", [text], a, d, lambda bw, bh, x=x, y=y: (x, y))
    for a, d, text in ov.get("pops", []):
        clip("pop", [text], a, d, lambda bw, bh: ((w - bw) / 2, h * 0.72 - round(30 * k) - round(18 * k)))
    for a, d, text in ov.get("notes", []):
        if ov.get("note_pos") == "bottom":
            clip("note", [text], a, d, lambda bw, bh: ((w - bw) / 2, h - bh - round(56 * k)))
        else:
            clip("note", [text], a, d, lambda bw, bh: (w - bw - round(84 * k), round(56 * k)))
    return sources, steps


def part_key(src, spans, quality, framing=None):
    """Cache key: the recording, its cuts, the quality, the filters' version, and framing / push / overlays."""
    st = Path(src).stat()
    raw = json.dumps([str(Path(src).resolve()), st.st_size, st.st_mtime_ns, spans, quality, CHAIN_VERSION, FPS, framing])
    return hashlib.sha1(raw.encode()).hexdigest()[:12]


def render_part(src, spans, out, quality, info, zooms=None, center=(0.5, 0.38), push=None, ov=None, broll_dir=None,
                grade="warm", ungraded=(), skin="none", pip=None, camera=None):
    if not info["audio"]:
        raise RenderError(f"{src} has no audio track")
    w, h = QUALITY[quality]["size"]
    zooms = zooms or [1.0] * len(spans)
    cx, cy = center
    ov = ov or {}
    # Decode only this part's section of the recording: seek to a whole frame a little before the first kept
    # stretch and stop after the last, then cut on times relative to that point. Same frames, far less decoding
    # when a part is a few lines from a long take.
    seek = max(0.0, (int(spans[0][0] * FPS) - FPS) / FPS)
    until = spans[-1][1] + 1.0
    spans = [(round(a - seek, 6), round(b - seek, 6)) for a, b in spans]
    skin_pre, skin_post = skin_filters(skin, w, h)
    # 16:9 at the source's own resolution (padding a non-16:9 source), then one zoompan per frame to the output
    # size: zoom 1 shows the whole frame, zoom 1.2 a window 1/1.2 the size, placed so the face keeps its position.
    vchain = [f"fps={FPS}", f"select='{keep_expr(spans, 0.5 / FPS)}'", "setpts=N/FRAME_RATE/TB", tonemap(info["transfer"]),
              "pad=w='max(iw,ceil(ih*16/9/2)*2)':h='max(ih,ceil(iw*9/16/2)*2)':x=(ow-iw)/2:y=(oh-ih)/2:color=0x0F2E2B",
              f"zoompan=z='{zoom_expr(spans, zooms, push)}':x='(iw-iw/zoom)*{cx}':y='(ih-ih/zoom)*{cy}':d=1:s={w}x{h}:fps={FPS}",
              "setsar=1", camera_fix(camera), GRADE_WARM, *skin_pre, SHARPEN, *skin_post,
              CINEMATIC if grade == "cinematic" else None, "format=yuv420p"]
    achain = [f"aselect='{keep_expr(spans)}'", "asetpts=N/SR/TB", "aresample=48000", VOICE_PRE]
    graph = [f"[0:v]{','.join(x for x in vchain if x)}[p0]"]
    inputs = (["-ss", f"{seek:.6f}"] if seek else []) + ["-to", f"{until:.6f}", "-i", str(src)]
    cur, n = "p0", 0

    def nxt():
        nonlocal n
        n += 1
        return f"p{n}"
    k_ = h / 1080
    face = None
    if ov.get("blur") or ov.get("pip"):
        face = find_face(src, [seek + a + (b - a) / 2 for a, b in spans[:: max(1, len(spans) // 6)]][:6], info)
    face = face or (cx, cy, 0.2)
    if min(zooms) > 1:                                    # the picture is zoomed everywhere: the face moved with it
        face = face_in_frame(face, min(zooms), center)
    # Background blur on the lines marked "> blur:": the picture blurred, with the speaker kept sharp through a
    # soft portrait mask.
    if ov.get("blur"):
        mask = Path(str(out) + ".mask.png")
        portrait_mask(mask, w, h, face)
        inputs += ["-loop", "1", "-framerate", str(FPS), "-i", str(mask)]
        mi = sum(1 for x in inputs if x == "-i") - 1
        en = "+".join(f"between(t,{a:.3f},{a + d:.3f})" for a, d in ov["blur"])
        graph.append(f"[p0]split=3[bk0][bk1][bk2]")
        graph.append(f"[bk2]gblur=sigma={round(8 * k_)}[bkb]")
        graph.append(f"[{mi}:v]format=gray,scale={w}:{h}[bkm]")
        graph.append(f"[bk1][bkm]alphamerge[bkf]")
        graph.append(f"[bkb][bkf]overlay=shortest=1[bkc]")
        o = nxt()
        graph.append(f"[bk0][bkc]overlay=eof_action=pass:enable='{en}'[{o}]")
        cur = o
    # Picture-in-picture: during "> layout: pip" the graphics fill the frame and the speaker sits in a square in a
    # bottom corner (style "pip"), cut around the face position from the full-resolution picture; with pip.move_s
    # the full frame shrinks into it and grows back out of it.
    q = pip or PIP
    spans_sq = square_spans(ov)
    put_square = None
    if spans_sq:
        o = nxt()
        graph.append(f"[{cur}]split[{o}][sqsrc]")
        cur = o
        put_square = square_layer(graph, inputs, "sqsrc", w, h, q, face, spans_sq, out)
    # B-roll cutaways: the clip covers the line's picture (graded like the camera; graphic clips as they are), the
    # voice carries on. Each clip input starts at its cutaway time (-itsoffset), so it is read only when needed
    # instead of being decoded ahead and held in memory.
    # Hand-overs: each clip starts two frames early, and one that another clip follows stays under it a little past
    # its end, so a frame where the next clip has not arrived yet shows the previous one, never the camera
    # (one-frame flashes in talk-02's first draft); the next one dissolves in over XFADE_S meanwhile.
    cuts = ov.get("cutaways", [])
    starts = [c[0] for c in cuts]
    joined = lambda t: any(abs(t - s_) < 1.5 / FPS for s_ in starts)
    for i, cut in enumerate(cuts):
        a, d, name = cut[:3]
        xfade = i > 0 and abs(cuts[i - 1][0] + cuts[i - 1][1] - a) < 1.5 / FPS
        # held on only under a clip that follows on: before the face comes back the square has grown over it, and
        # a clip held past that end showed for two frames after the square was gone
        tail = (XFADE_S + 2 / FPS) if joined(a + d) else 0.0
        first = a < 0.5 / FPS                         # carried over from the previous part: on screen from frame 0
        skip = cut[3] if len(cut) > 3 else 0.0        # seconds into the clip (carried over from the previous part)
        name, _, inpoint = name.partition("#")          # "ski.mp4#30.5": the clip from 30.5 s
        skip += float(inpoint or 0)
        clip = Path(broll_dir) / name
        cinfo = probe(clip)
        # One decoding thread per clip: each thread holds its own 4K frames, and a part can have twenty clips.
        inputs += (["-ss", f"{skip:.3f}"] if skip else []) + ["-threads", "1", "-stream_loop", "-1",
                                                              *(() if first else ("-itsoffset", f"{a - PRE_S:.3f}")),
                                                              "-i", str(clip)]
        k = sum(1 for x in inputs if x == "-i") - 1   # input index of this clip
        chain = [f"fps={FPS}", tonemap(cinfo["transfer"]), f"scale={w}:{h}:force_original_aspect_ratio=increase", f"crop={w}:{h}",
                 "setsar=1", *(() if name in ungraded else (GRADE_WARM, SHARPEN)),
                 # a clip on from frame 0 is timed from its own first frame, so it can't arrive a frame late
                 f"trim=duration={d + tail:.3f},setpts=PTS-STARTPTS" if first else
                 f"trim=start={max(0.0, a - PRE_S):.3f}:end={a + d + tail:.3f}",
                 f"format=yuva420p,fade=t=in:st={a:.3f}:d={XFADE_S}:alpha=1" if xfade else "format=yuv420p"]
        graph.append(f"[{k}:v]{','.join(x for x in chain if x)}[c{i}]")
        o = nxt()
        graph.append(f"[{cur}][c{i}]overlay=eof_action=pass:enable='between(t,{a:.3f},{a + d + tail:.3f})'[{o}]")
        cur = o
    if put_square:
        cur = put_square(cur, nxt)
    # Chapter cards and lower thirds.
    sources, steps = card_filters(ov, w, h, Path(str(out) + ".text"), q)
    for i, src_f in enumerate(sources):
        graph.append(f"{src_f}[s{i}]")
    for step in steps:
        o = nxt()
        if step[0] == "overlay":
            xy = f"x={step[3]}:y={step[4]}:" if len(step) > 3 else ""
            graph.append(f"[{cur}][s{step[1]}]overlay={xy}eof_action=pass:enable='{step[2]}'[{o}]")
        else:
            graph.append(f"[{cur}]{step[1]}[{o}]")
        cur = o
    # A faint still grain over the whole frame (the brand's emerald fields band on YouTube's re-encode otherwise).
    graph.append(f"[{cur}]{GRAIN},format=yuv420p[v]")
    graph.append(f"[0:a]{','.join(achain)}[a]")
    gfile = Path(str(out) + ".filter")
    gfile.write_text(";\n".join(graph))
    tmp = Path(str(out) + ".part.mkv")
    try:
        ffmpeg(*inputs, "-/filter_complex", str(gfile), "-map", "[v]", "-map", "[a]",
               "-c:v", "libx264", "-preset", QUALITY[quality]["preset"], "-crf", QUALITY[quality]["crf"],
               "-g", str(FPS * 2), "-pix_fmt", "yuv420p", "-r", str(FPS),
               "-c:a", "pcm_s16le", "-ar", "48000", str(tmp))
        os.replace(tmp, out)
    finally:
        tmp.unlink(missing_ok=True)
        gfile.unlink(missing_ok=True)
        Path(str(out) + ".mask.png").unlink(missing_ok=True)
        for png in [*Path(out).parent.glob(Path(out).name + ".sq*.png"), *Path(out).parent.glob(Path(out).name + ".pl*.png")]:
            png.unlink(missing_ok=True)
        shutil.rmtree(str(out) + ".text", ignore_errors=True)
    got = probe(out)
    want = sum(b - a for a, b in spans)
    if abs(got["duration"] - want) > 0.1:
        raise RenderError(f"{Path(src).name}: rendered {got['duration']:.2f}s, expected {want:.2f}s")


STEREO = "pan=stereo|c0=c0|c1=c0"   # the voice is mono; the file is dual-mono stereo (reads ≈ 3 dB louder than mono)


def measure_loudness(path, pre=""):
    r = subprocess.run(["ffmpeg", "-hide_banner", "-nostdin", "-i", str(path), "-vn", "-af",
                        f"{pre + ',' if pre else ''}loudnorm=I={TARGET_LUFS}:TP=-1.5:LRA=11:print_format=json", "-f", "null", "-"],
                       capture_output=True, text=True)
    s = r.stderr
    i = s.rfind("{")
    try:
        return json.loads(s[i:s.rfind("}") + 1])
    except Exception:
        return None


def recording_gains(parts, part_files, log=print):
    """Gain (dB) per recording that brings its voice to the level of the whole episode: each part's integrated
    loudness (cached next to it), joined per recording weighted by length, limited to ±9 dB."""
    import math
    rows = []
    for fi, part in zip(part_files, parts):
        side = part.with_suffix(".lufs.json")
        if side.exists():
            r = json.loads(side.read_text())
        else:
            m = measure_loudness(part, pre=STEREO)
            li = float(m["input_i"]) if m and m.get("input_i") not in (None, "-inf") else None
            r = {"i": li, "d": probe(part)["duration"]}
            side.write_text(json.dumps(r))
        if r["i"] is not None and r["i"] > -60:
            rows.append((fi, r["i"], r["d"]))
    if not rows:
        return {}
    power = lambda xs: 10 * math.log10(sum(d * 10 ** (li / 10) for li, d in xs) / sum(d for _, d in xs))
    ref = power([(li, d) for _, li, d in rows])
    gains = {}
    for fi in sorted({r[0] for r in rows}):
        lv = power([(li, d) for f, li, d in rows if f == fi])
        gains[fi] = max(-9.0, min(9.0, ref - lv))
    if any(abs(g) >= 0.5 for g in gains.values()):
        log("  levels: " + ", ".join(f"part {fi + 1} {g:+.1f} dB" for fi, g in gains.items()))
    return gains


def ffmetadata(chapters, total, title):
    esc = lambda t: str(t).replace("\\", "\\\\").replace("=", "\\=").replace(";", "\\;").replace("#", "\\#").replace("\n", " ")
    L = [";FFMETADATA1", f"title={esc(title)}"]
    for i, (t, name) in enumerate(chapters):
        end = chapters[i + 1][0] if i + 1 < len(chapters) else total
        L += ["[CHAPTER]", "TIMEBASE=1/1000", f"START={int(t * 1000)}", f"END={int(end * 1000)}", f"title={esc(name)}"]
    return "\n".join(L) + "\n"


def render_episode(files, spans_by_file, build, quality, title, chapters, log=print, framings=None, center=(0.5, 0.38),
                   push=None, overlays=None, broll_dir=None, grade="warm", ungraded=(), skin="none", pip=None, camera=None):
    """files: [Path]; spans_by_file: {index: [(a, b)]}; framings: {index: [zoom per stretch]};
    ungraded: b-roll names drawn by graphics.py (shown as they are, not graded like footage).
    Returns (final path, duration, loudness)."""
    framings = framings or {}
    overlays = overlays or {}
    parts_dir = build / "parts"
    parts_dir.mkdir(parents=True, exist_ok=True)
    parts, part_files = [], []
    for fi, src in enumerate(files):
        spans = spans_by_file.get(fi)
        if not spans:
            continue
        info = probe(src)
        zooms = framings.get(fi) or [1.0] * len(spans)
        ov = overlays.get(fi) or {}
        used = sorted({c[2] for c in ov.get("cutaways", [])} & set(ungraded))
        q = pip or PIP
        key = part_key(src, spans, quality, [zooms, list(center), push, ov, grade, used, skin,
                                             PIP_KEY_V1 if q == PIP else q] + ([camera] if camera else []))
        # Found by content, not position: a part moved by an insert earlier in the edit is reused as it is.
        out = next(iter(sorted(parts_dir.glob(f"*-{quality}-{key}.mkv"))), parts_dir / f"{fi:03d}-{quality}-{key}.mkv")
        kept = sum(b - a for a, b in spans)
        # The b-roll files a part was made with (size and time): a part whose clip has changed since, e.g. a
        # re-rendered slide, is made again. A cached part without this record adopts the files as they are now.
        clips = {}
        for c in ov.get("cutaways", []):
            f = Path(broll_dir) / c[2].partition("#")[0]
            if f.exists():
                clips[f.name] = [f.stat().st_size, f.stat().st_mtime_ns]
        made_with = out.with_suffix(".clips.json")
        if out.exists():
            if not made_with.exists():
                made_with.write_text(json.dumps(clips))
            elif json.loads(made_with.read_text()) != clips:
                changed = sorted(k for k in clips if json.loads(made_with.read_text()).get(k) != clips[k])
                log(f"  part {fi + 1}/{len(files)}: {', '.join(changed) or 'b-roll'} changed since it was made: making it again")
                out.unlink()
        if out.exists():
            log(f"  part {fi + 1}/{len(files)} {src.name}: cached ({kept:.1f}s of {info['duration']:.1f}s)")
        else:
            close = sum(1 for z in zooms if z != min(zooms))
            extras = [f"{len(ov[k])} {k}" for k in ("chapters", "cards", "pops", "notes", "cutaways", "pip", "moves", "blur") if ov.get(k)]
            log(f"  part {fi + 1}/{len(files)} {src.name}: {len(spans)} stretch(es), {kept:.1f}s of {info['duration']:.1f}s"
                + (f" · {close} punch-in(s)" if close else "") + "".join(f" · {e}" for e in extras)
                + (" · HDR→SDR" if tonemap(info["transfer"]) else ""))
            render_part(src, spans, out, quality, info, zooms, center, push, ov, broll_dir, grade, ungraded, skin, q, camera)
            made_with.write_text(json.dumps(clips))
        parts.append(out)
        part_files.append(fi)
    if not parts:
        raise RenderError("nothing is kept: every line is unticked in edit.md")
    for old in parts_dir.glob(f"*-{quality}-*.mkv"):          # parts no longer in the edit
        if old not in parts and not old.name.endswith(".part.mkv"):
            old.unlink()
            old.with_suffix(".clips.json").unlink(missing_ok=True)
            old.with_suffix(".lufs.json").unlink(missing_ok=True)

    # The picture goes from the parts straight into the final file (no joined copy: at 4K that is several GB more
    # on the disk); only the voice is joined first, as a small WAV, to measure its loudness.
    lst = build / "parts.txt"
    lst.write_text("".join(f"file '{p.resolve()}'\n" for p in parts))
    voice = build / f"voice-{quality}.wav"
    gains = recording_gains(parts, part_files, log)
    if any(abs(g) >= 0.5 for g in gains.values()):
        # Takes recorded on different days or at another distance from the mic differ in level: each recording's
        # voice is brought to the episode's level before the final gain, so the sound stays even across takes.
        lvl_dir = build / "levelled"
        lvl_dir.mkdir(exist_ok=True)
        wavs = []
        for fi, part in zip(part_files, parts):
            wav = lvl_dir / f"{part.stem}_{gains[fi]:+.2f}.wav"
            if not wav.exists():
                ffmpeg("-i", str(part), "-map", "0:a", "-af", f"volume={gains[fi]:.2f}dB", "-c:a", "pcm_s24le", str(wav))
            wavs.append(wav)
        alst = build / "parts_audio.txt"
        alst.write_text("".join(f"file '{wv.resolve()}'\n" for wv in wavs))
        ffmpeg("-f", "concat", "-safe", "0", "-i", str(alst), "-c:a", "pcm_s24le", str(voice))
        for old in lvl_dir.glob("*.wav"):
            if old not in wavs:
                old.unlink()
    else:
        ffmpeg("-f", "concat", "-safe", "0", "-i", str(lst), "-map", "0:a", "-c:a", "pcm_s24le", str(voice))
    total = sum(probe(p)["duration"] for p in parts)

    # Loudness like the reels (render.mjs): measure, apply the exact gain, limit peaks. Dependable at any length,
    # where loudnorm's two-pass mode can miss the target by a few dB.
    m = measure_loudness(voice, pre=STEREO)
    gain = TARGET_LUFS - float(m["input_i"]) if m and m.get("input_i") not in (None, "-inf") else 0.0
    ln = f"volume={gain:.2f}dB,alimiter=limit=0.84:level=false:attack=3:release=50"
    meta = build / "chapters.ffmeta"
    meta.write_text(ffmetadata(chapters, total, title))
    final = build / f"{build.parent.name}_{quality}.mp4"
    ffmpeg("-f", "concat", "-safe", "0", "-i", str(lst), "-i", str(voice), "-i", str(meta), "-map", "0:v", "-map", "1:a",
           "-map_metadata", "2", "-map_chapters", "2", "-c:v", "copy", "-af", f"{STEREO},{ln},aresample=48000",
           "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(final))
    voice.unlink(missing_ok=True)
    after = measure_loudness(final)
    return final, total, (float(after["input_i"]) if after else None)
