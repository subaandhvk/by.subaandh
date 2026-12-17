"""Cut a take 'zoomed out' for a 9:16 reel: the whole camera frame scaled so the face is `face_px` tall, centred on
the face, over a blurred, darkened copy of the same frame. Usage: wide_take.py <src> <in> <out_s> <face cx,cy,h> <face_px> <face_y> <dst>
Face cx,cy,h are in the source's pixels as displayed (a phone take's rotation applied). A landscape band stays inside
the frame; a frame-tall band (a vertical phone take) may be lowered so the face sits under the top third, the room
above it filled with the blurred copy (fade_band.py then fades that edge into the background)."""
import json, subprocess, sys
if len(sys.argv) != 8:
    sys.exit(__doc__)
src, t0, t1, face, face_px, face_y, dst = sys.argv[1:8]
cx, cy, fh = map(float, face.split(","))
st = json.loads(subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height:stream_side_data=rotation",
                                "-of", "json", src], capture_output=True, text=True, check=True).stdout)["streams"][0]
W, H = st["width"], st["height"]
if abs(int(next((d.get("rotation", 0) for d in st.get("side_data_list", []) if "rotation" in d), 0))) == 90:
    W, H = H, W
s = float(face_px) / fh
fw, fhh = round(W * s / 2) * 2, round(H * s / 2) * 2
cw = min(1080, fw)
x0 = int(min(max(0, cx * s - cw / 2), fw - cw))
top = max(0, float(face_y) - cy * s)
if fhh < 1920:
    top = min(top, 1920 - fhh)
top = int(top)
bw = round(W * 1920 / H / 2) * 2                        # background: the frame scaled to cover 1080×1920
if bw < 1080:
    bg = f"scale=1080:-2,crop=1080:1920:0:{int(max(0, cy * 1080 / W - 960))}"
else:
    bg = f"scale=-2:1920,crop=1080:1920:{int(min(max(0, cx * 1920 / H - 540), bw - 1080))}:0"
vf = (f"[0:v]split[a][b];[a]{bg},gblur=sigma=45,eq=brightness=-0.16:saturation=0.85[bg];"
      f"[b]scale={fw}:{fhh}:flags=lanczos,crop={cw}:{min(fhh, 1920 + 2)}:{x0}:0[fg];[bg][fg]overlay={(1080 - cw) // 2}:{top},format=yuv420p[v]")
subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", t0, "-to", t1, "-i", src, "-filter_complex", vf, "-map", "[v]", "-map", "0:a",
                "-c:v", "libx264", "-crf", "16", "-preset", "medium", "-c:a", "aac", "-b:a", "256k", dst], check=True)
print(dst, f"scale {s:.3f}, band {fhh}px at y={top}")
