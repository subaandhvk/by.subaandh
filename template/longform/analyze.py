"""Measure the editing style of a reference video → styles/<name>.json (structure and rhythm only).

    npm run long -- analyze <video file> --name <style> [--no-speech] [--force]

What is measured (never copied: footage, music, graphics, words):
  shots        scene cuts (ffmpeg scene score) plus sudden face-size jumps (punch-ins that are not scene cuts)
  faces        2 frames a second through OpenCV's bundled frontal-face detector: is a face on screen, how big
  speaker      a shot with a face in at least half its samples; anything else is a cutaway (b-roll, graphics)
  zoom levels  speaker shots' face sizes, clustered; relative sizes become punch.zooms (e.g. [1.0, 1.25])
  hold         how long a framing usually stays: the quarter-point of speaker shot lengths → punch.hold_min_s
  pauses       gaps between words (whisper transcript): the gap most pauses stay under → pause_keep
  cutaways     per minute and typical length, kept for part 2 (b-roll cutaways)
Your own framing (punch.center) is not taken from the reference: it belongs to your camera setup.
"""
import datetime as dt
import json
import re
import statistics as st
import subprocess
from pathlib import Path

SAMPLE_FPS = 2
SCENE = 0.3              # ffmpeg scene score above which a frame starts a new shot
FACE_JUMP = 0.12         # face size change (12 %) between samples that counts as a punch-in cut
SPEAKER_FACE_SHARE = 0.5
LEVEL_GAP = 0.08         # face sizes within 8 % belong to the same framing


class AnalyzeError(Exception):
    pass


# ---------------------------------------------------------------- measuring (I/O)
def scene_cuts(path):
    r = subprocess.run(["ffmpeg", "-hide_banner", "-nostdin", "-i", str(path), "-an", "-vf",
                        f"scale=320:-2,select='gt(scene,{SCENE})',showinfo", "-f", "null", "-"],
                       capture_output=True, text=True)
    if r.returncode != 0:
        raise AnalyzeError(f"ffmpeg could not read {path}:\n{r.stderr.strip()[-400:]}")
    return [float(m) for m in re.findall(r"pts_time:([0-9.]+)", r.stderr)]


def face_samples(path, width=640):
    """[(t, face height as a fraction of the frame or None, centre x, centre y)] at SAMPLE_FPS."""
    import cv2
    import numpy as np
    pr = json.loads(subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                                    "stream=width,height:stream_side_data=rotation", "-of", "json", str(path)],
                                   capture_output=True, text=True).stdout)
    s = pr["streams"][0]
    w0, h0 = s["width"], s["height"]
    rot = abs(int(next((d.get("rotation", 0) for d in s.get("side_data_list", []) if "rotation" in d), 0)))
    if rot in (90, 270):
        w0, h0 = h0, w0
    h = int(round(h0 * width / w0 / 2) * 2)
    cascade = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
    proc = subprocess.Popen(["ffmpeg", "-v", "error", "-nostdin", "-i", str(path), "-an", "-vf",
                             f"fps={SAMPLE_FPS},scale={width}:{h},format=gray", "-f", "rawvideo", "-"], stdout=subprocess.PIPE)
    out, n, size = [], 0, width * h
    while True:
        buf = proc.stdout.read(size)
        if len(buf) < size:
            break
        img = np.frombuffer(buf, np.uint8).reshape(h, width)
        faces = cascade.detectMultiScale(img, scaleFactor=1.1, minNeighbors=6, minSize=(max(24, h // 20),) * 2)
        t = n / SAMPLE_FPS
        if len(faces):
            x, y, fw, fh = max(faces, key=lambda f: f[3])
            out.append((t, fh / h, (x + fw / 2) / width, (y + fh / 2) / h))
        else:
            out.append((t, None, None, None))
        n += 1
    proc.wait()
    return out


# ---------------------------------------------------------------- analysis (pure)
def shots(duration, cuts, samples):
    """Shot boundaries from scene cuts plus face-size jumps; per shot: duration, face share, median face size."""
    bounds = sorted(set(round(c, 2) for c in cuts if 0 < c < duration))
    faces = [(t, f) for t, f, _, _ in samples if f]
    for (t1, f1), (t2, f2) in zip(faces, faces[1:]):
        if t2 - t1 <= 1.0 / SAMPLE_FPS + 1e-6 and max(f1, f2) / min(f1, f2) > 1 + FACE_JUMP:
            mid = round((t1 + t2) / 2, 2)
            if all(abs(mid - b) > 0.75 for b in bounds):
                bounds.append(mid)
    bounds = [0.0] + sorted(bounds) + [duration]
    out = []
    for a, b in zip(bounds, bounds[1:]):
        if b - a < 0.2:
            continue
        inside = [f for t, f, _, _ in samples if a <= t < b]
        sizes = [f for f in inside if f]
        out.append({"start": a, "end": b, "dur": b - a,
                    "face_share": (len(sizes) / len(inside)) if inside else 0.0,
                    "face": st.median(sizes) if sizes else None})
    return out


def zoom_levels(speaker):
    """Cluster speaker shots by face size; levels with ≥ 2 shots or ≥ 10 % of speaker time, relative to the widest."""
    if not speaker:
        return [1.0], {}
    total = sum(s["dur"] for s in speaker)
    clusters = []
    for s in sorted(speaker, key=lambda s: s["face"]):
        if clusters and s["face"] <= st.mean(x["face"] for x in clusters[-1]) * (1 + LEVEL_GAP):
            clusters[-1].append(s)
        else:
            clusters.append([s])
    keep = [c for c in clusters if len(c) >= 2 or sum(x["dur"] for x in c) >= 0.1 * total]
    if not keep:
        return [1.0], {}
    base = st.mean(x["face"] for x in keep[0])
    levels = [min(2.0, round(st.mean(x["face"] for x in c) / base * 20) / 20) for c in keep]
    levels = sorted(set(levels))
    level_of = {}
    for c in keep:
        lv = min(2.0, round(st.mean(x["face"] for x in c) / base * 20) / 20)
        for s in c:
            level_of[id(s)] = lv
    return levels, level_of


def quantile(xs, q):
    xs = sorted(xs)
    if not xs:
        return None
    k = (len(xs) - 1) * q
    lo = int(k)
    return xs[lo] + (xs[min(lo + 1, len(xs) - 1)] - xs[lo]) * (k - lo)


def summarize(duration, shot_list, words):
    speaker = [s for s in shot_list if s["face"] and s["face_share"] >= SPEAKER_FACE_SHARE]
    is_speaker = {id(s) for s in speaker}
    cutaways = [s for s in shot_list if id(s) not in is_speaker]
    levels, level_of = zoom_levels(speaker)
    both = [(a, b) for a, b in zip(shot_list, shot_list[1:]) if id(a) in is_speaker and id(b) in is_speaker]
    changes = sum(1 for a, b in both if level_of.get(id(a)) != level_of.get(id(b)))
    pairs = len(both)
    hold = quantile([s["dur"] for s in speaker], 0.25)
    gaps = [b["start"] - a["end"] for a, b in zip(words, words[1:])
            if a.get("end") is not None and b.get("start") is not None and b["start"] - a["end"] > 0.05]
    p90 = quantile(gaps, 0.9)
    pause_keep = round(min(0.8, max(0.15, p90)) * 20) / 20 if p90 is not None else None
    minutes = duration / 60 if duration else 1
    measured = {
        "duration_s": round(duration, 1),
        "shots": len(shot_list),
        "cuts_per_min": round((len(shot_list) - 1) / minutes, 1),
        "avg_shot_s": round(duration / max(1, len(shot_list)), 2),
        "speaker_share": round(sum(s["dur"] for s in speaker) / duration, 2) if duration else 0,
        "zoom_levels": levels,
        "punch_change_share": round(changes / pairs, 2) if pairs else 0,
        "speaker_hold_p25_s": round(hold, 2) if hold else None,
        "cutaways_per_min": round(len(cutaways) / minutes, 1),
        "cutaway_median_s": round(st.median([s["dur"] for s in cutaways]), 2) if cutaways else None,
        "words_per_min": round(len(words) / minutes) if words else None,
        "pause_p90_s": round(p90, 2) if p90 is not None else None,
    }
    style = {"punch": {"zooms": levels if len(levels) > 1 or not speaker else [1.0],
                       "hold_min_s": max(1.0, round((hold or 2.0) * 2) / 2)}}
    if pause_keep is not None:
        style["pause_keep"] = pause_keep
        style["pause_max"] = round(max(0.4, pause_keep * 2), 2)
    notes = []
    if not speaker:
        notes.append("no face found on screen: punch-ins could not be measured (zooms set to [1.0])")
    elif len(levels) == 1:
        notes.append("the speaker framing never changes size: no punch-ins (zooms [1.0])")
    if not words:
        notes.append("speech not analysed: pause settings left at your defaults")
    return measured, style, notes


def analyze(path, name, words=None, log=print):
    path = Path(path)
    if not path.exists():
        raise AnalyzeError(f"{path} not found")
    dur = float(json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "json",
                                           str(path)], capture_output=True, text=True).stdout)["format"]["duration"])
    log(f"  scene cuts …")
    cuts = scene_cuts(path)
    log(f"  faces ({SAMPLE_FPS} frames a second) …")
    samples = face_samples(path)
    shot_list = shots(dur, cuts, samples)
    measured, style, notes = summarize(dur, shot_list, words or [])
    return {"name": name,
            "made_from": {"file": path.name, "duration_s": round(dur, 1), "analysed": dt.date.today().isoformat()},
            "measured": measured, "style": style,
            "for_part2": {"cutaways_per_min": measured["cutaways_per_min"], "cutaway_median_s": measured["cutaway_median_s"]},
            "notes": notes}
