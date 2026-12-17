#!/usr/bin/env python3
"""Reference videos: download (yt-dlp), keep in the bucket, measure their editing style.

    npm run ref -- get <url> [<url>...] --name <style> [--cookies-from-browser <browser>]
    npm run ref -- push <style>        upload references/<style>/ videos to the bucket
    npm run ref -- pull <style>        download what this machine is missing
    npm run ref -- ls [<style>]        styles in the bucket, or one style's files
    npm run ref -- analyze <style>     styles/<style>-<file>.json per video, combined into styles/<style>.json

Videos live in references/<style>/ (gitignored) and in the bucket at references/<style>/; never in the repo, never
reposted. sources.json (url, title, uploader, when downloaded) is kept in git. Analysis copies structure and rhythm
only (template/longform/analyze.py).
"""
import datetime as dt
import json
import os
import re
import shutil
import statistics as stats
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path.insert(0, str(HERE.parent / "assets"))
from store import StoreError, configured, load_config, md5_file, open_store  # noqa: E402

REFS = ROOT / "references"
STYLES = ROOT / "styles"
VIDEO_EXT = {".mp4", ".mov", ".m4v", ".webm", ".mkv"}
NAME = re.compile(r"[a-z0-9][a-z0-9-]*")


def say(s=""):
    print(s, flush=True)


def die(s):
    print(f"✖ {s}", file=sys.stderr)
    sys.exit(1)


def opts(args):
    pos, o, it = [], {}, iter(args)
    for a in it:
        if a.startswith("--"):
            k = a[2:]
            o[k] = next(it, None) if k in ("name", "cookies-from-browser") else True
        else:
            pos.append(a)
    return pos, o


def style_name(n):
    if not n or not NAME.fullmatch(n):
        die("style name: lowercase letters, digits and dashes, e.g. calm-talking-head")
    return n


def videos(d):
    return sorted(p for p in d.iterdir() if p.is_file() and p.suffix.lower() in VIDEO_EXT) if d.is_dir() else []


def store():
    cfg = load_config()
    if not configured(cfg):
        die("No bucket configured: run template/cloud/setup.sh (writes live/cloud.json), or set FT_BUCKET.")
    return open_store(cfg)


# ---------------------------------------------------------------- pure helpers (tested)
def file_stem(info):
    """A stable, safe file name for a download: <site>-<id>."""
    site = re.sub(r"[^a-z0-9]+", "", str(info.get("extractor_key") or info.get("extractor") or "video").lower()) or "video"
    vid = re.sub(r"[^A-Za-z0-9_-]+", "", str(info.get("id") or "")) or "x"
    return f"{site}-{vid}"


def combine(profiles):
    """Per-video analyze profiles → one style: the median of each setting; zooms from the most common level count."""
    st = [p["style"] for p in profiles]
    out = {}
    holds = [s["punch"]["hold_min_s"] for s in st if s.get("punch", {}).get("hold_min_s")]
    zl = [s["punch"]["zooms"] for s in st if len(s.get("punch", {}).get("zooms", [])) > 1]
    punch = {}
    if zl:
        n = stats.mode(len(z) for z in zl)
        same = [z for z in zl if len(z) == n]
        punch["zooms"] = [round(stats.median(z[i] for z in same) * 20) / 20 for i in range(n)]
    if holds:
        punch["hold_min_s"] = round(stats.median(holds) * 2) / 2
    if punch:
        out["punch"] = punch
    for k in ("pause_keep", "pause_max"):
        v = [s[k] for s in st if s.get(k) is not None]
        if v:
            out[k] = round(stats.median(v) * 20) / 20
    if "pause_keep" in out and "pause_max" in out and out["pause_max"] < out["pause_keep"]:
        out["pause_max"] = out["pause_keep"]
    return out


# ---------------------------------------------------------------- commands
def cmd_get(args):
    pos, o = opts(args)
    name = style_name(o.get("name"))
    if not pos:
        die("usage: npm run ref -- get <url> [<url>...] --name <style>")
    try:
        import yt_dlp
    except ImportError:
        die("yt-dlp is not installed: .venv/bin/pip install -r requirements.txt")
    try:   # trust the system's certificates (as git and the browser do), so a network that re-signs HTTPS still works
        import truststore
        truststore.inject_into_ssl()
    except ImportError:
        pass
    d = REFS / name
    d.mkdir(parents=True, exist_ok=True)
    src_file = d / "sources.json"
    sources = json.loads(src_file.read_text()) if src_file.exists() else []
    ydl_opts = {
        "format": "bv*[height<=1920][ext=mp4]+ba[ext=m4a]/b[ext=mp4]/bv*+ba/b",
        "merge_output_format": "mp4",
        "outtmpl": str(d / "%(extractor_key)s-%(id)s.%(ext)s"),
        "noplaylist": True,
        "quiet": True,
        "noprogress": True,
        "no_warnings": False,
        "ffmpeg_location": shutil.which("ffmpeg"),
    }
    if o.get("cookies-from-browser"):   # opt-in only: reads that browser's cookies for sites that need a login
        ydl_opts["cookiesfrombrowser"] = (o["cookies-from-browser"],)
    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        for url in pos:
            say(f"▸ {url}")
            try:
                info = ydl.extract_info(url, download=True)
            except Exception as e:  # yt-dlp raises its own DownloadError with a readable message
                msg = str(e).replace("\x1b[0;31mERROR:\x1b[0m ", "")
                say(f"  ✖ {msg.strip()[:300]}")
                if re.search(r"login|cookies|rate-limit|private", msg, re.I):
                    say("    This site wants a login: add --cookies-from-browser chrome (reads your browser's cookies).")
                continue
            got = Path((info.get("requested_downloads") or [{}])[0].get("filepath") or ydl.prepare_filename(info))
            if not got.exists():
                say(f"  ✖ downloaded, but {got.name} is not in references/{name}/")
                continue
            out = d / f"{file_stem(info)}{got.suffix.lower()}"
            if got != out:
                os.replace(got, out)
            dur = info.get("duration")
            sources = [s for s in sources if s.get("file") != out.name] + [{
                "file": out.name, "url": info.get("webpage_url") or url, "title": info.get("title"),
                "uploader": info.get("uploader") or info.get("channel"), "duration_s": round(dur, 1) if dur else None,
                "downloaded": dt.date.today().isoformat()}]
            say(f"  ✔ references/{name}/{out.name}  {info.get('height') or '?'}p  {round(dur or 0, 1)} s")
    if sources:
        src_file.write_text(json.dumps(sorted(sources, key=lambda s: s["file"]), indent=2, ensure_ascii=False) + "\n")
    say(f"\nNext: npm run ref -- push {name}   then   npm run ref -- analyze {name}")


def cmd_push(args):
    pos, o = opts(args)
    name = style_name(pos[0] if pos else None)
    files = videos(REFS / name)
    if not files:
        die(f"no videos in references/{name}/")
    s = store()
    have = s.list(f"references/{name}/")
    for p in files:
        key = f"references/{name}/{p.name}"
        md5 = md5_file(p)
        r = have.get(key)
        if r is not None and getattr(r, "md5", None) == md5:
            say(f"  = {p.name} in sync")
            continue
        if r is not None and not o.get("force"):
            say(f"  ≠ {p.name} differs from the bucket's copy: left alone (--force to replace)")
            continue
        s.upload(p, key, md5, replace=getattr(r, "generation", None) if r is not None else None)
        say(f"  ↑ {p.name}  {p.stat().st_size / 1e6:.1f} MB")


def cmd_pull(args):
    pos, _ = opts(args)
    name = style_name(pos[0] if pos else None)
    s = store()
    d = REFS / name
    d.mkdir(parents=True, exist_ok=True)
    got = 0
    for key in sorted(s.list(f"references/{name}/")):
        dest = d / key.rsplit("/", 1)[1]
        if dest.exists():
            continue
        s.download(key, dest)
        got += 1
        say(f"  ↓ {dest.name}")
    say(f"✔ {got} file(s) downloaded to references/{name}/")


def cmd_ls(args):
    pos, _ = opts(args)
    s = store()
    items = s.list(f"references/{pos[0]}/" if pos else "references/")
    if not items:
        say("Nothing under references/ in the bucket yet.")
    for key, r in sorted(items.items()):
        say(f"  {key[len('references/'):]:<60} {r.size / 1e6:8.1f} MB")


def cmd_analyze(args):
    pos, o = opts(args)
    name = style_name(pos[0] if pos else None)
    files = videos(REFS / name)
    if not files:
        die(f"no videos in references/{name}/ (npm run ref -- pull {name})")
    profiles = []
    for p in files:
        sub = f"{name}-{re.sub(r'[^a-z0-9-]+', '-', p.stem.lower()).strip('-')}"
        r = subprocess.run(["node", str(ROOT / "template" / "scripts" / "long.mjs"), "analyze", str(p), "--name", sub, "--force"],
                           cwd=ROOT)
        if r.returncode != 0:
            die(f"analysis failed for {p.name}")
        profiles.append(json.loads((STYLES / f"{sub}.json").read_text()))
    out = STYLES / f"{name}.json"
    if out.exists() and not o.get("force"):
        die(f"styles/{name}.json exists (add --force to replace it with the combined style)")
    combined = {"name": name, "made_from": {"files": [p.name for p in files], "analysed": dt.date.today().isoformat(),
                                            "videos": f"bucket only: references/{name}/"},
                "measured": {pr["name"]: pr["measured"] for pr in profiles}, "style": combine(profiles),
                "notes": ["style: the median of each per-video setting; zooms from the videos with the most common number of levels."]}
    out.write_text(json.dumps(combined, indent=2, ensure_ascii=False) + "\n")
    say(f"✔ styles/{name}.json  {json.dumps(combined['style'])}")
    say(f"  Use it: npm run long -- style <episode> {name}")


def selftest():
    assert file_stem({"extractor_key": "Instagram", "id": "C9x_1-a"}) == "instagram-C9x_1-a"
    assert file_stem({"extractor": "generic", "id": "../../etc"}) == "generic-etc"
    p = lambda z, h, k, m: {"style": {"punch": {"zooms": z, "hold_min_s": h}, "pause_keep": k, "pause_max": m}}
    c = combine([p([1.0, 1.15, 1.25, 1.45], 2.0, 0.15, 0.4), p([1.0, 2.0], 1.5, 0.3, 0.6), p([1.0, 1.15, 1.3, 1.55], 1.0, 0.2, 0.4)])
    assert c == {"punch": {"zooms": [1.0, 1.15, 1.3, 1.5], "hold_min_s": 1.5}, "pause_keep": 0.2, "pause_max": 0.4}, c
    assert combine([{"style": {"punch": {"zooms": [1.0]}}}]) == {}
    print("ref: 4 checks ok")


COMMANDS = {"get": cmd_get, "push": cmd_push, "pull": cmd_pull, "ls": cmd_ls, "analyze": cmd_analyze}

if __name__ == "__main__":
    a = sys.argv[1:]
    if a and a[0] == "--test":
        selftest()
    elif not a or a[0] not in COMMANDS:
        print(__doc__)
        sys.exit(0 if not a else 1)
    else:
        try:
            COMMANDS[a[0]](a[1:])
        except StoreError as e:
            die(str(e))
