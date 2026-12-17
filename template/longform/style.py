"""Editing style for long-form episodes: the choices that make an edit feel a certain way, as settings.

An episode's style = DEFAULT, then the saved style (styles/talk-explainer.json, the long-form house style), then
anything written inline in episode.json:

    "style": "talk-explainer"                                    use the saved style
    "style": {"base": "talk-explainer", "pip": {"corner": "left"}}   the saved style with changes
    "style": {"pause_keep": 0.25}                                the defaults with changes

Settings:
  pause_max, pause_keep   pauses longer than pause_max are shortened to pause_keep (seconds)
  punch.zooms             framings cycled at cuts, as zoom factors: [1.0, 1.2] = wide, then 20 % closer
                          ([1.0] turns punch-ins off). Shot in 4K for a 1080p output, up to 2.0 stays sharp.
  punch.hold_min_s        keep a framing at least this long before switching at the next cut
  punch.center            where the zoom closes in, as [x, y] fractions of the frame (your face's position)
  push.after_s, push.zoom a stretch longer than after_s pushes in slowly to zoom× its framing (0 turns it off)
  cards.chapter           a title card at each "## Chapter" in edit.md, for chapter_s seconds
  cards.lower_s           how long a "> card: …" lower third stays on screen
  cards.pop_s             how long a "> pop: …" keyword pop-up stays on screen
  cards.note_pos          where a "> note: …" pill sits: "top_right" or "bottom" (centred, near the bottom edge)
  cards.cutaway_min_s     every "> broll:" cutaway (graphics too) stays at least this long, running over the next
                          line(s) if its own line is shorter; a later cutaway waits until then, or takes over on
                          its own word once the earlier one has had its minimum (0 = line length)
  grade                   "warm" (the reels' grade) or "cinematic" (warm, softer contrast, vignette, light grain)
  camera                  a correction for one recording's light, before the grade and skin (null = none). Set it in
                          an episode's episode.json, never in a saved style: {"balance": [r, g, b] channel gains,
                          0.8–1.2 (white balance), "lift": midtone lift 0–0.1 (exposure on the face), "saturation":
                          0.8–1.2}. talk-03: a magenta-warm room → {"balance": [0.95, 1.0, 1.04], "lift": 0.04, …}
  skin                    "none", "smooth" (light smoothing of flat skin areas, features kept; not an AI retouch),
                          "bright" (midtone lift on the face, colours unchanged), "smooth_bright" (both) or
                          "studio" (midtone lift, smoothing on skin only through a skin-tone mask with pores kept,
                          blotches evened, a faint glow, fine grain; classic filters, not an AI retouch)
  pip                     the speaker's square in "> layout: pip" (the graphics fill the frame behind it):
    corner                "left" or "right" (bottom corner); graphics.py keeps its layouts clear of that corner
    size, margin          the box's height as a share of the frame height; its distance from the edges (px at 1080p)
    aspect                its width / height: 1 = a square, 1.333 = a 4:3 rectangle (graphics.py keeps a 450 px
                          zone clear in the corner, so keep size × aspect × 1080 + margin under 450)
    radius                rounded corners (px at 1080p; 0 = square corners)
    border, border_color, border_opacity
                          the frame around it: width (px at 1080p, 0 = none), a brand colour name (cream, taupe,
                          beige or white; never gold, which stays for the one key number) and its opacity
    move_s                0: the layout cuts. Above 0: the full-screen face shrinks into the square over move_s
                          (power3.inOut) when a "> layout: pip" line starts, and grows back the same way so it is
                          full screen again on the first word of a "> layout: full" line
    full_every_s          a reminder when the graphics run longer than this without the full-screen face (0 = off)
    end_clear_s           a reminder when a card, pop-up, graphic or the square falls in the last end_clear_s seconds
                          (YouTube's end screen goes there), or when the episode does not end on the face (0 = off)

The defaults are calm on purpose (long form is less intense than reels): a framing holds at least 4 s, the close
framing is 15 % closer, and long stretches breathe with a barely visible push.
"""
import copy
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
STYLES = ROOT / "styles"

DEFAULT = {
    "pause_max": 0.7,
    "pause_keep": 0.35,
    "punch": {"zooms": [1.0, 1.15], "hold_min_s": 4.0, "center": [0.5, 0.38]},
    "push": {"after_s": 8.0, "zoom": 1.04},
    "cards": {"chapter": True, "chapter_s": 2.0, "lower_s": 3.0, "pop_s": 1.8, "cutaway_min_s": 0.0, "note_pos": "top_right"},
    "grade": "warm",
    "camera": None,
    "skin": "none",
    "pip": {"corner": "left", "size": 0.30, "aspect": 1.0, "margin": 48, "radius": 0, "border": 3, "border_color": "taupe",
            "border_opacity": 1.0, "move_s": 0.0, "full_every_s": 0, "end_clear_s": 0},
}
PIP_KEYS = set(DEFAULT["pip"])
BORDER_COLOURS = ("cream", "taupe", "beige", "white")


class StyleError(Exception):
    pass


def merge(base, over):
    out = copy.deepcopy(base)
    for k, v in (over or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = merge(out[k], v)
        else:
            out[k] = copy.deepcopy(v)
    return out


def saved(name):
    p = STYLES / f"{name}.json"
    if not p.exists():
        have = ", ".join(sorted(x.stem for x in STYLES.glob("*.json"))) if STYLES.is_dir() else ""
        raise StyleError(f'style "{name}" not found in styles/. Saved styles: {have or "none yet"} '
                         "(the long-form style is talk-explainer)")
    return json.loads(p.read_text()).get("style", {})


def resolve(spec):
    """episode.json "style" (missing, a name, or an object) → full style dict, validated."""
    if spec is None:
        s = copy.deepcopy(DEFAULT)
    elif isinstance(spec, str):
        s = merge(DEFAULT, saved(spec))
    elif isinstance(spec, dict):
        base = merge(DEFAULT, saved(spec["base"])) if spec.get("base") else DEFAULT
        s = merge(base, {k: v for k, v in spec.items() if k != "base"})
    else:
        raise StyleError('"style" must be a saved style name or an object')
    validate(s)
    return s


def validate(s):
    errs = []
    num = lambda v: isinstance(v, (int, float)) and not isinstance(v, bool)
    known = {"pause_max", "pause_keep", "punch", "push", "cards", "grade", "camera", "skin", "pip"}
    errs += [f'unknown style setting "{k}"' for k in s if k not in known]
    if not (num(s.get("pause_keep")) and 0 <= s["pause_keep"] <= 2):
        errs.append("pause_keep must be a number of seconds between 0 and 2")
    if not (num(s.get("pause_max")) and s["pause_max"] >= s.get("pause_keep", 0)):
        errs.append("pause_max must be a number ≥ pause_keep")
    p = s.get("punch") or {}
    errs += [f'unknown punch setting "{k}"' for k in p if k not in {"zooms", "hold_min_s", "center"}]
    z = p.get("zooms")
    if not (isinstance(z, list) and z and all(num(x) and 1.0 <= x <= 2.0 for x in z)):
        errs.append("punch.zooms must be a list of zoom factors between 1.0 and 2.0, e.g. [1.0, 1.2]")
    if not (num(p.get("hold_min_s")) and p["hold_min_s"] >= 0):
        errs.append("punch.hold_min_s must be a number of seconds ≥ 0")
    c = p.get("center")
    if not (isinstance(c, list) and len(c) == 2 and all(num(x) and 0 <= x <= 1 for x in c)):
        errs.append("punch.center must be [x, y] with fractions between 0 and 1")
    pu = s.get("push") or {}
    errs += [f'unknown push setting "{k}"' for k in pu if k not in {"after_s", "zoom"}]
    if not (num(pu.get("after_s")) and pu["after_s"] >= 0):
        errs.append("push.after_s must be a number of seconds ≥ 0 (0 turns the push off)")
    if not (num(pu.get("zoom")) and 1.0 <= pu["zoom"] <= 1.2):
        errs.append("push.zoom must be between 1.0 and 1.2")
    ca = s.get("cards") or {}
    errs += [f'unknown cards setting "{k}"' for k in ca if k not in {"chapter", "chapter_s", "lower_s", "pop_s", "cutaway_min_s", "note_pos"}]
    if ca.get("note_pos", "top_right") not in ("top_right", "bottom"):
        errs.append('cards.note_pos must be "top_right" or "bottom"')
    if not isinstance(ca.get("chapter"), bool):
        errs.append("cards.chapter must be true or false")
    for k in ("chapter_s", "lower_s", "pop_s"):
        if not (num(ca.get(k)) and 0.5 <= ca[k] <= 10):
            errs.append(f"cards.{k} must be between 0.5 and 10 seconds")
    if not (num(ca.get("cutaway_min_s")) and 0 <= ca["cutaway_min_s"] <= 10):
        errs.append("cards.cutaway_min_s must be between 0 and 10 seconds")
    if s.get("skin") not in ("none", "smooth", "bright", "smooth_bright", "studio"):
        errs.append('skin must be "none", "smooth", "bright", "smooth_bright" or "studio"')
    if s.get("grade") not in ("warm", "cinematic"):
        errs.append('grade must be "warm" or "cinematic"')
    cam = s.get("camera")
    if cam is not None:
        if not isinstance(cam, dict) or set(cam) - {"balance", "lift", "saturation"}:
            errs.append('camera must be null or {"balance": [r, g, b], "lift": …, "saturation": …}')
        else:
            b = cam.get("balance", [1, 1, 1])
            if not (isinstance(b, list) and len(b) == 3 and all(num(x) and 0.8 <= x <= 1.2 for x in b)):
                errs.append("camera.balance must be three channel gains [r, g, b] between 0.8 and 1.2")
            if not (num(cam.get("lift", 0)) and 0 <= cam.get("lift", 0) <= 0.1):
                errs.append("camera.lift must be between 0 and 0.1")
            if not (num(cam.get("saturation", 1)) and 0.8 <= cam.get("saturation", 1) <= 1.2):
                errs.append("camera.saturation must be between 0.8 and 1.2")
    q = s.get("pip") or {}
    errs += [f'unknown pip setting "{k}"' for k in q if k not in PIP_KEYS]
    checks = [
        ("corner", lambda v: v in ("left", "right"), 'pip.corner must be "left" or "right"'),
        ("size", lambda v: num(v) and 0.15 <= v <= 0.5, "pip.size must be a share of the frame height between 0.15 and 0.5"),
        ("aspect", lambda v: num(v) and 0.5 <= v <= 2.0, "pip.aspect must be a width / height between 0.5 and 2"),
        ("margin", lambda v: num(v) and 0 <= v <= 200, "pip.margin must be between 0 and 200 px"),
        ("radius", lambda v: num(v) and 0 <= v <= 60, "pip.radius must be between 0 and 60 px"),
        ("border", lambda v: num(v) and 0 <= v <= 10, "pip.border must be between 0 and 10 px"),
        ("border_color", lambda v: v in BORDER_COLOURS, f"pip.border_color must be one of {', '.join(BORDER_COLOURS)} (gold stays for the key number)"),
        ("border_opacity", lambda v: num(v) and 0 <= v <= 1, "pip.border_opacity must be between 0 and 1"),
        ("move_s", lambda v: num(v) and (v == 0 or 0.2 <= v <= 1.5), "pip.move_s must be 0 (a cut) or between 0.2 and 1.5 s"),
        ("full_every_s", lambda v: num(v) and (v == 0 or v >= 20), "pip.full_every_s must be 0 (off) or at least 20 s"),
        ("end_clear_s", lambda v: num(v) and 0 <= v <= 30, "pip.end_clear_s must be between 0 and 30 s"),
    ]
    errs += [msg for k, ok, msg in checks if not ok(q.get(k))]
    if errs:
        raise StyleError("style: " + "; ".join(errs))


def framings(spans_by_file, n_files, zooms, hold_min_s):
    """Zoom factor for every kept stretch: {file: [zoom, …]}. The framing changes only at a cut, and only once the
    current one has been on screen for hold_min_s, so runs of short stretches don't flicker. Continues across files."""
    out, i, held, first = {}, 0, 0.0, True
    for fi in range(n_files):
        spans = spans_by_file.get(fi) or []
        zs = []
        for a, b in spans:
            if not first and held >= hold_min_s and len(zooms) > 1:
                i, held = (i + 1) % len(zooms), 0.0
            first = False
            zs.append(zooms[i])
            held += b - a
        if spans:
            out[fi] = zs
    return out
