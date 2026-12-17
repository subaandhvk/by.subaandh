#!/usr/bin/env python3
"""Long-form episodes (16:9, talking head on camera): cut from the transcript, edit as text, render.

    npm run long -- new <id> --title "…" [--style <saved style>]   (style: talk-explainer, the default)
                                          episodes/<id>/: episode.json, camera/ (your recordings), broll/ (part 2)
    npm run long -- cut <id> [--force]    pull media, transcribe camera/ (cached), cut fillers, long pauses,
                                          retakes and false starts → episodes/<id>/edit.md (the edit, as text)
    npm run long -- style <id> [<style>]  show the episode's editing style, or use a saved one (styles/<name>.json)
    npm run long -- graphics <id> [--force]
                                          graphics.json → stat cards and chart clips in broll/ (use with "> broll:")
    npm run long -- render <id> [--final|--1440|--4k]
                                          read edit.md → build/<id>_draft.mp4 (720p, fast), _final.mp4 (1080p), _1440.mp4 or _4k.mp4,
                                          chapters.txt (YouTube description) and <id>.srt (captions)

Recordings: put them in episodes/<id>/camera/ (or the bucket, episodes/<id>/camera/); several files are joined in
name order. Edit by ticking lines in edit.md and adding "## Chapter" headings; render again. Lines play in the
order they stand in edit.md: move a line (even one from another recording) to play it there. Nothing is deleted.
"""
import json
import os
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / "template" / "scripts"))
import edit  # noqa: E402
import graphics as gfx  # noqa: E402
import render  # noqa: E402
import style as styles  # noqa: E402

VIDEO_EXT = {".mov", ".mp4", ".m4v", ".mkv", ".webm"}
CATEGORIES = ("finance",)   # money is the only niche


def say(*a):
    print(*a, flush=True)


def die(msg):
    print(f"\n✖ {msg}", file=sys.stderr, flush=True)
    sys.exit(1)


def opts(args):
    pos, o, it = [], {}, iter(args)
    for a in it:
        if a.startswith("--"):
            k = a[2:]
            o[k] = next(it, "") if k in ("title", "category", "style", "name") else True
        else:
            pos.append(a)
    return pos, o


def episode_dir(eid, must_exist=True):
    d = ROOT / "episodes" / eid
    if must_exist and not (d / "episode.json").exists():
        die(f"episodes/{eid}/episode.json not found. Create it: npm run long -- new {eid} --title \"…\"")
    return d


def camera_files(d):
    return sorted(p for p in (d / "camera").iterdir() if p.suffix.lower() in VIDEO_EXT and not p.name.startswith(".")) \
        if (d / "camera").is_dir() else []


def pull_media(eid):
    """Same as builds of reels: fetch what the bucket has and this machine doesn't (no-op without a bucket)."""
    if "--offline" in sys.argv:
        return
    r = subprocess.run([sys.executable, str(ROOT / "template" / "assets" / "cli.py"), "configured"], capture_output=True, text=True)
    if r.returncode != 0:
        return
    say("▸ Media: pull missing files from the bucket")
    if subprocess.run([sys.executable, str(ROOT / "template" / "assets" / "cli.py"), "pull", eid, "--auto"]).returncode != 0:
        die("could not pull the media (see above). Add --offline to use what is on this machine.")


# ---------------------------------------------------------------- commands
def cmd_new(args):
    pos, o = opts(args)
    if len(pos) != 1 or not o.get("title"):
        die('usage: npm run long -- new <id> --title "…" [--style talk-explainer]')
    eid = pos[0]
    d = episode_dir(eid, must_exist=False)
    if (d / "episode.json").exists():
        die(f"episodes/{eid} already exists")
    cat = o.get("category") or "finance"
    if cat and cat not in CATEGORIES:
        die(f"category must be one of {', '.join(CATEGORIES)}")
    for sub in ("camera", "broll"):
        (d / sub).mkdir(parents=True, exist_ok=True)
    spec = {"id": eid, "title": o["title"], "category": cat, "format": "16:9"}
    name = o.get("style") or "talk-explainer"   # the long-form style (styles/talk-explainer.json)
    try:
        styles.resolve(name)
    except styles.StyleError as e:
        die(str(e))
    spec["style"] = name
    (d / "episode.json").write_text(json.dumps(spec, indent=2) + "\n")
    say(f"✔ episodes/{eid}/  Put the recordings in camera/ (or gs://<bucket>/episodes/{eid}/camera/), then: npm run long -- cut {eid}")


def load(eid):
    d = episode_dir(eid)
    meta = json.loads((d / "episode.json").read_text())
    try:
        meta["_style"] = styles.resolve(meta.get("style"))
    except styles.StyleError as e:
        die(f"episodes/{eid}/episode.json {e}")
    return d, meta


def spans_for(sentences, meta):
    st = meta["_style"]
    return edit.intervals(sentences, render.FPS, max_pause=st["pause_max"], keep_pause=st["pause_keep"])


def cmd_cut(args):
    pos, o = opts(args)
    if len(pos) != 1:
        die("usage: npm run long -- cut <id> [--force]")
    eid = pos[0]
    d, meta = load(eid)
    pull_media(eid)
    files = camera_files(d)
    if not files:
        die(f"no recordings in episodes/{eid}/camera/")
    build = d / "build"
    cache = build / "cache" / "whisper"
    cache.mkdir(parents=True, exist_ok=True)
    import transcribe as T  # template/scripts/transcribe.py: same whisperx setup and cache as reels
    model = os.environ.get("REEL_WHISPER_MODEL", "small.en")
    say(f"▸ Transcribe {len(files)} recording(s) (whisperx {model}, cached)")
    words, durations = [], []
    for f in files:
        info = render.probe(f)
        durations.append(info["duration"])
        say(f"  {f.name}  {edit.ts(info['duration'])}")
        words.append(T.desmear(T.transcribe_file(str(f), str(cache), model)))
    (build / "transcript.json").write_text(json.dumps({"files": [f.name for f in files], "durations": durations,
                                                       "model": model, "words": words}))
    sentences = edit.mark_retakes(edit.split_sentences(words))
    md = d / "edit.md"
    if md.exists() and not o.get("force"):
        problems = edit.apply_md(md.read_text(), sentences)
        say(f"  edit.md already exists: kept your ticks and chapters" + (f" ({'; '.join(problems)})" if problems else ""))
        return
    spans = spans_for(sentences, meta)
    st = edit.stats(sentences, spans, durations)
    md.write_text(edit.render_md(meta["title"], sentences, [f"camera/{f.name}" for f in files], st))
    say(f"✔ episodes/{eid}/edit.md  {len(sentences)} lines · source {edit.ts(st['source'])} → kept {edit.ts(st['kept'])}"
        f" · {st['cut_lines']} line(s) unticked automatically")
    say(f"  Review it (untick to cut, '## Title' for chapters), then: npm run long -- render {eid}")


def cmd_render(args):
    pos, o = opts(args)
    if len(pos) != 1:
        die("usage: npm run long -- render <id> [--final|--1440|--4k]")
    eid = pos[0]
    d, meta = load(eid)
    build = d / "build"
    tj = build / "transcript.json"
    md = d / "edit.md"
    if not tj.exists() or not md.exists():
        die(f"run the cut first: npm run long -- cut {eid}")
    t = json.loads(tj.read_text())
    files = [d / "camera" / n for n in t["files"]]
    missing = [f.name for f in files if not f.exists()]
    if missing:
        pull_media(eid)
        missing = [f.name for f in files if not f.exists()]
        if missing:
            die(f"recordings missing from camera/: {', '.join(missing)}")
    sentences = edit.mark_retakes(edit.split_sentences(t["words"]))
    problems = edit.apply_md(md.read_text(), sentences)
    if problems:
        die("edit.md: " + "; ".join(problems))
    # Lines play in edit.md order: each run of lines from one recording becomes a part ("files" from here on).
    sentences, sources = edit.sequence(sentences)
    if len(sources) > len({*sources}):
        say(f"  {len(sources)} part(s) from {len({*sources})} recording(s): lines were moved in edit.md")
    files = [files[i] for i in sources]
    spans = spans_for(sentences, meta)
    offsets, total = edit.file_offsets(spans, len(files))
    punch = meta["_style"]["punch"]
    frames = styles.framings(spans, len(files), punch["zooms"], punch["hold_min_s"])
    chs = edit.chapters(sentences, spans, offsets)
    ovs, notes = edit.overlays(sentences, spans, offsets, chs, meta["_style"])
    notes += edit.layout_notes(ovs, offsets, total, meta["_style"])
    for n in notes:
        say(f"⚠  {n}")
    wanted = sorted({c[2].partition("#")[0] for ov in ovs.values() for c in ov["cutaways"]})
    if any(not (d / "broll" / name).exists() for name in wanted):
        pull_media(eid)
    missing = [name for name in wanted if not (d / "broll" / name).exists()]
    if missing:
        die(f"b-roll named in edit.md is missing from episodes/{eid}/broll/: {', '.join(missing)}")
    quality = "4k" if o.get("4k") else "1440" if o.get("1440") else "final" if o.get("final") else "draft"
    size = {"draft": "720p, fast", "final": "1080p", "1440": "1440p", "4k": "2160p"}[quality]
    say(f"▸ Render {quality} ({size}): {edit.ts(sum(t['durations']))} → {edit.ts(total)}")
    try:
        final, dur, lufs = render.render_episode(files, spans, build, quality, meta["title"], chs, log=say,
                                                  framings=frames, center=punch["center"], push=meta["_style"]["push"],
                                                  overlays=ovs, broll_dir=d / "broll", grade=meta["_style"]["grade"],
                                                  ungraded=graphic_names(d), skin=meta["_style"]["skin"],
                                                  pip=meta["_style"]["pip"], camera=meta["_style"]["camera"])
    except render.RenderError as e:
        die(str(e))
    (build / "chapters.txt").write_text(edit.youtube_chapters(chs))
    (build / f"{eid}.srt").write_text(edit.captions(sentences, spans, offsets))
    say(f"✔ {final.relative_to(ROOT)}  {edit.ts(dur)}" + (f" · {lufs:.1f} LUFS" if lufs is not None else ""))
    say(f"  {len(chs)} chapter(s) → {(build / 'chapters.txt').relative_to(ROOT)} · captions → {(build / f'{eid}.srt').relative_to(ROOT)}")
    for p in edit.chapter_problems(chs, dur):
        say(f"⚠  {p}")
    if abs(dur - total) > 0.2:
        say(f"⚠  rendered {dur:.2f}s but the edit adds up to {total:.2f}s")


def graphic_names(d):
    """b-roll files shown as they are, not graded like footage: the clips graphics.py draws for this episode, plus
    the files listed in graphics.json "ungraded" (screen recordings already placed on the brand background)."""
    g = d / "graphics.json"
    if not g.exists():
        return set()
    spec = json.loads(g.read_text())
    return {f"{n}.mp4" for n in spec.get("clips", {})} | set(spec.get("ungraded", []))


def cmd_graphics(args):
    """Render the episode's graphic clips (graphics.json → broll/<name>.mp4)."""
    pos, o = opts(args)
    if len(pos) != 1:
        die("usage: npm run long -- graphics <id> [--force]")
    d, _ = load(pos[0])
    say(f"▸ Graphics for episodes/{pos[0]}")
    try:
        names = gfx.build(d, log=say, force=bool(o.get("force")))
    except gfx.GraphicsError as e:
        die(f"graphics.json: {e}")
    say(f"✔ {len(names)} clip(s) in episodes/{pos[0]}/broll/ · use one under a line in edit.md: > broll: <name>.mp4")


def cmd_style(args):
    """Show an episode's resulting style, or set it to a saved one: npm run long -- style <id> [<saved style>]."""
    pos, _ = opts(args)
    if not pos:
        die("usage: npm run long -- style <id> [<saved style name>]")
    d, meta = load(pos[0])
    if len(pos) > 1:
        try:
            styles.resolve(pos[1])
        except styles.StyleError as e:
            die(str(e))
        spec = {k: v for k, v in meta.items() if not k.startswith("_")}
        spec["style"] = pos[1]
        (d / "episode.json").write_text(json.dumps(spec, indent=2) + "\n")
        meta["_style"] = styles.resolve(pos[1])
        say(f"✔ episodes/{pos[0]} now uses style \"{pos[1]}\" (render again to apply)")
    say(json.dumps(meta["_style"], indent=2))


COMMANDS = {"new": cmd_new, "cut": cmd_cut, "render": cmd_render, "graphics": cmd_graphics, "style": cmd_style}

if __name__ == "__main__":
    if len(sys.argv) < 2 or sys.argv[1] not in COMMANDS:
        print(__doc__)
        sys.exit(0 if len(sys.argv) < 2 else 1)
    COMMANDS[sys.argv[1]]([a for a in sys.argv[2:] if a != "--offline"])
