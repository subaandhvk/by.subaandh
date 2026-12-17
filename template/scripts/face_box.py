#!/usr/bin/env python3
"""Where the face is in each take, as fractions of the reel's 9:16 frame (the centre crop media.mjs makes):
{"<file>": {"cx", "cy", "w", "h"}} — the median over five frames of OpenCV's bundled face detector, or null.
Cached by file name, size and date in the given cache file, so a build only looks at new takes.

    python template/scripts/face_box.py <cache.json> <take> [<take> …]   → JSON on stdout
"""
import hashlib
import json
import os
import subprocess
import sys


def probe(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height:format=duration",
                        "-of", "json", path], capture_output=True, text=True)
    j = json.loads(r.stdout or "{}")
    s = (j.get("streams") or [{}])[0]
    return s.get("width"), s.get("height"), float((j.get("format") or {}).get("duration") or 0)


def find(path):
    import cv2
    import numpy as np
    cas = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
    _, _, dur = probe(path)
    found = []
    for k in range(5):
        t = dur * (0.15 + 0.7 * k / 4)
        r = subprocess.run(["ffmpeg", "-hide_banner", "-nostdin", "-loglevel", "error", "-ss", f"{t:.3f}", "-i", path,
                            "-frames:v", "1", "-f", "image2pipe", "-vcodec", "png", "-"], capture_output=True)
        fr = cv2.imdecode(np.frombuffer(r.stdout, np.uint8), cv2.IMREAD_COLOR) if r.returncode == 0 and r.stdout else None
        if fr is None:
            continue
        H, W = fr.shape[:2]                                   # as displayed (ffmpeg applies the rotation)
        cw, ch = min(W, H * 9 / 16), min(H, W * 16 / 9)        # the 9:16 centre crop
        ox, oy = (W - cw) / 2, (H - ch) / 2
        sc = 540 / W
        g = cv2.cvtColor(cv2.resize(fr, (540, round(H * sc))), cv2.COLOR_BGR2GRAY)
        faces = cas.detectMultiScale(g, 1.1, 6, minSize=(36, 36))
        if len(faces):
            x, y, fw, fh = max(faces, key=lambda f: f[2] * f[3])
            x, y, fw, fh = x / sc, y / sc, fw / sc, fh / sc
            found.append(((x + fw / 2 - ox) / cw, (y + fh / 2 - oy) / ch, fw / cw, fh / ch))
    if not found:
        return None
    med = lambda i: round(sorted(f[i] for f in found)[len(found) // 2], 4)
    return {"cx": med(0), "cy": med(1), "w": med(2), "h": med(3)}


def main():
    cache_path, files = sys.argv[1], sys.argv[2:]
    cache = json.load(open(cache_path)) if os.path.exists(cache_path) else {}
    out = {}
    for f in files:
        st = os.stat(f)
        key = hashlib.sha1(f"{os.path.basename(f)}|{st.st_size}|{int(st.st_mtime)}".encode()).hexdigest()[:16]
        if key not in cache:
            cache[key] = find(f)
        out[f] = cache[key]
    os.makedirs(os.path.dirname(cache_path), exist_ok=True)
    with open(cache_path, "w") as fh:
        json.dump(cache, fh, indent=1)
    print(json.dumps(out))


if __name__ == "__main__":
    main()
