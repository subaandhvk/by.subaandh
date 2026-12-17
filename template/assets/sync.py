"""Which files belong to a reel, and what pull / push would do. Pure planning plus a local checksum cache.

A reel's media lives in reels/<id>/takes, vo and broll on disk, and at reels/<id>/takes|vo|broll/ in the store;
an episode's in episodes/<id>/camera, broll and youtube. The finished render (<dir>/build/<id>_final.mp4, or _4k.mp4 for an episode) goes to
<kind>/<id>/renders/ on push.

Rules, the same for pull and push:
  only on one side      → copied to the other side
  same checksum         → nothing to do
  different checksum    → conflict: left alone unless --force (pull --force: the store wins; push --force: local wins)
Nothing is ever deleted on either side. Placeholder media (…_placeholder.*, *.words.json) is never uploaded.
"""
import json
import os
from dataclasses import dataclass
from pathlib import Path

from store import md5_file

MEDIA_DIRS = {"reels": ("takes", "vo", "broll"), "episodes": ("camera", "broll", "youtube")}   # youtube/: thumbnail, captions
MEDIA_EXT = {".mov", ".mp4", ".m4v", ".mkv", ".webm", ".wav", ".m4a", ".mp3", ".aac", ".aif", ".aiff", ".flac",
             ".jpg", ".jpeg", ".png", ".webp", ".heic", ".srt"}
CACHE = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "ft-subaandh" / "md5.json"


def is_media(name):
    n = Path(name).name
    return (not n.startswith(".") and "_placeholder" not in n and not n.endswith(".words.json")
            and Path(n).suffix.lower() in MEDIA_EXT)


def kind(d):
    return "episodes" if Path(d).parent.name == "episodes" else "reels"


def prefix(d):
    """Store prefix of a reel or episode folder: reels/<id>/ or episodes/<id>/."""
    return f"{kind(d)}/{Path(d).name}/"


def media_dirs(d):
    return MEDIA_DIRS[kind(d)]


NESTED_DIRS = {"broll"}   # reel.json b-roll paths are relative to broll/ and may sit in subfolders (broll/insta360/x.mp4)


def _visible(rel):
    return all(part and not part.startswith(".") and part != ".." for part in Path(rel).parts)


def local_media(reel_dir):
    """{store name: local path} for the reel's media folders, as the pipeline reads them: top level only, except
    broll/, whose subfolders are included."""
    out = {}
    for d in media_dirs(reel_dir):
        folder = reel_dir / d
        if folder.is_dir():
            files = folder.rglob("*") if d in NESTED_DIRS else folder.iterdir()
            for p in sorted(files):
                rel = p.relative_to(folder).as_posix()
                if p.is_file() and is_media(p.name) and _visible(rel):
                    out[f"{prefix(reel_dir)}{d}/{rel}"] = p
    return out


def render_files(reel_dir):
    """Finished renders: <id>_final.mp4, <id>_4k.mp4 for a long-form episode rendered in 4K, and <id>_preview.mp4
    (a short clip to check a change before the full render)."""
    out = []
    for kind in ("final", "4k", "preview"):
        p = reel_dir / "build" / f"{reel_dir.name}_{kind}.mp4"
        if p.exists():
            out.append((f"{prefix(reel_dir)}renders/{p.name}", p))
    return out


def local_path(reel_dir, name):
    """reels/<id>/takes/x.mov → <reel_dir>/takes/x.mov (media folders only; subfolders only under broll/)."""
    rest = name[len(prefix(reel_dir)):]
    d, _, f = rest.partition("/")
    if d not in media_dirs(reel_dir) or not f or ("/" in f and d not in NESTED_DIRS) or not _visible(f):
        return None
    return reel_dir / d / f


class Checksums:
    """md5 per local file, recomputed only when size or modification time changes (4K takes are large)."""

    def __init__(self, path=CACHE):
        self.path = Path(path)
        try:
            self.data = json.loads(self.path.read_text())
        except Exception:
            self.data = {}
        self.dirty = False

    def get(self, p):
        p = Path(p)
        st = p.stat()
        key = str(p.resolve())
        hit = self.data.get(key)
        if hit and hit["size"] == st.st_size and hit["mtime"] == st.st_mtime_ns:
            return hit["md5"]
        md5 = md5_file(p)
        self.put(p, md5)
        return md5

    def put(self, p, md5):
        st = Path(p).stat()
        self.data[str(Path(p).resolve())] = {"size": st.st_size, "mtime": st.st_mtime_ns, "md5": md5}
        self.dirty = True

    def save(self):
        if self.dirty:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.data))
            os.replace(tmp, self.path)
            self.dirty = False


@dataclass
class Item:
    name: str            # store name
    path: Path           # local path
    state: str           # "local-only" | "remote-only" | "same" | "differs"
    size: int
    md5: str = ""        # local md5 when known
    generation: int = 0  # store generation when present


def plan(reel_dir, remote, sums, with_render=False):
    """Compare the reel's local media with the store listing. Returns a list of Items, sorted by name."""
    local = local_media(reel_dir)
    if with_render:
        for name, p in render_files(reel_dir):
            local[name] = p
    names = set(local) | {n for n in remote if is_media(n) and (local_path(reel_dir, n) or n in local)}
    items = []
    for n in sorted(names):
        lp = local.get(n) or local_path(reel_dir, n)
        rm = remote.get(n)
        if n in local and rm is None:
            items.append(Item(n, lp, "local-only", lp.stat().st_size, sums.get(lp)))
        elif n not in local:
            items.append(Item(n, lp, "remote-only", rm.size, "", rm.generation))
        else:
            md5 = sums.get(lp)
            items.append(Item(n, lp, "same" if md5 == rm.md5 else "differs", lp.stat().st_size, md5, rm.generation))
    return items


def human(n):
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
