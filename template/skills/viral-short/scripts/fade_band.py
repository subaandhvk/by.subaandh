"""Fade a wide_take band's top and bottom into the brand background (#171513, warm charcoal) instead of the blurred room.
Usage: fade_band.py <src> <top> <bottom> <dst> [fade_px] [max_opacity] [band_edge] [colour]   (band rows as measured; fade 200 px inside, or fade_px for a
softer edge, e.g. 420 over a bright wall; solid 40 px outside. A bottom below 1920 leaves the bottom edge alone)"""
import subprocess, sys, numpy as np, cv2, os
src, top, bot, dst = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), sys.argv[4]
FI, FO = (int(sys.argv[5]) if len(sys.argv) > 5 else 200), 40
MAXA = float(sys.argv[6]) if len(sys.argv) > 6 else 1.0   # how opaque the fade colour gets (1 = solid; 0.75 lets a quarter of the room show)
EDGE = int(sys.argv[7]) if len(sys.argv) > 7 else None     # wide_take's band edge (its "band … at y=" line); 0 = none (the frame fills the top)
COLOUR = sys.argv[8].lstrip("#") if len(sys.argv) > 8 else None   # another fade colour, e.g. 141414 (charcoal) for a dark shade behind headlines
y = np.arange(1920, dtype=float)
a = np.clip(np.maximum((top + FI - y) / (FI + FO), (y - (bot - FI)) / (FI + FO)), 0, 1)
a = a * a * (3 - 2 * a)   # smoothstep
img = np.zeros((1920, 1080, 4), np.uint8); img[..., 0], img[..., 1], img[..., 2] = 0x13, 0x15, 0x17   # #171513 (BGR order): the by.subaandh background.
# Not yet calibrated: ft's emerald needed a pre-shifted colour to land on the brand after the warm grade and studio-skin
# lift. Measure the first by.subaandh render and adjust (ENGINE.md -> Known limits).
if MAXA < 1 and EDGE != 0:
    # See-through fade over a band edge: solid down to 10 px below the edge (or 125 px above `top` when the edge isn't
    # given): the blurred filler above it shows as a hard line otherwise; then a long, soft ease to MAXA over 420 px (a
    # short one reads as a second edge; measured on Short-11, 17 Dec 2026).
    hold = EDGE + 10 if EDGE else top - 125
    h = np.clip((hold + 420 - y) / 420, 0, 1); h = h * h * (3 - 2 * h)
    a = np.maximum(a * MAXA, h * a)
else:
    a = a * MAXA
if COLOUR:
    r, g, b = (int(COLOUR[i:i + 2], 16) for i in (0, 2, 4)); img[..., 0], img[..., 1], img[..., 2] = b, g, r
img[..., 3] = (a[:, None] * 255).astype(np.uint8)
mp = dst + ".fade.png"; cv2.imwrite(mp, img)
subprocess.run(["ffmpeg","-v","error","-y","-i",src,"-loop","1","-i",mp,"-filter_complex","[0:v][1:v]overlay=0:0:shortest=1,format=yuv420p[v]",
                "-map","[v]","-map","0:a","-c:v","libx264","-crf","16","-preset","medium","-c:a","copy",dst],check=True)
os.remove(mp); print(dst)
