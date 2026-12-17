#!/usr/bin/env python3
"""Media in Google Cloud Storage, per video: gs://<bucket>/reels/<id>/takes|vo|broll|renders/ for reels and
gs://<bucket>/episodes/<id>/camera|broll|renders/ for long-form episodes. <id> can be either.

    npm run assets -- check                      config, credentials and bucket access
    npm run assets -- ls [<id>]                  reels in the bucket, or one reel's files
    npm run assets -- status <id>                what pull / push would do
    npm run assets -- pull <id> [--force]        download what is missing locally (--force: the bucket wins conflicts)
    npm run assets -- push <id> [--force]        upload new local media and the final render (--force: local wins)
    npm run assets -- link <id> [<file>] [--hours N]
                                                 private link to the render (or a file) for a phone, default 12 h, max 48 h

`npm run build` and `npm run placeholders` pull a reel's missing media first. Nothing is ever deleted.
"""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from store import ROOT, StoreError, configured, load_config, open_store  # noqa: E402
from sync import Checksums, human, plan, prefix  # noqa: E402


def say(*a):
    print(*a, flush=True)


def die(msg):
    print(f"\n✖ {msg}", file=sys.stderr, flush=True)
    sys.exit(1)


def reel_dir(rid):
    """reels/<id> or episodes/<id>, whichever exists."""
    found = [d for d, spec in ((ROOT / "reels" / rid, "reel.json"), (ROOT / "episodes" / rid, "episode.json")) if (d / spec).exists()]
    if not found:
        die(f"no reels/{rid}/reel.json or episodes/{rid}/episode.json")
    if len(found) > 1:
        die(f"{rid} exists as both a reel and an episode; rename one")
    return found[0]


def flags(args):
    pos = [a for a in args if not a.startswith("--")]
    opts = {}
    it = iter(args)
    for a in it:
        if a.startswith("--"):
            k = a[2:]
            opts[k] = next(it, True) if k in ("hours",) else True
    return pos, opts


def store():
    cfg = load_config()
    if not configured(cfg):
        die("No bucket configured: run template/cloud/setup.sh (writes live/cloud.json), or set FT_BUCKET.")
    return open_store(cfg)


# ---------------------------------------------------------------- commands
def cmd_check(args):
    s = store()
    say(f"Store       {s.describe()}")
    say(f"Identity    {s.identity()}")
    t = time.time()
    n = len(s.list("reels/"))
    say(f"Access      ok: listed {n} object(s) under reels/ in {time.time() - t:.1f}s")


def cmd_ls(args):
    pos, _ = flags(args)
    s = store()
    if not pos:
        found = {}
        for k in ("reels", "episodes"):
            for name, r in s.list(f"{k}/").items():
                parts = name.split("/")
                if len(parts) >= 3:
                    c, b = found.get((k, parts[1]), (0, 0))
                    found[(k, parts[1])] = (c + 1, b + r.size)
        if not found:
            say(f"Nothing in {s.describe()} yet. Upload with: npm run assets -- push <id>")
        for (k, rid), (c, b) in sorted(found.items()):
            say(f"  {k[:-1]:<8} {rid:<28} {c:>4} file(s)  {human(b):>9}")
        return
    pre = prefix(reel_dir(pos[0]))
    for name, r in sorted(s.list(pre).items()):
        say(f"  {name[len(pre):]:<44} {human(r.size):>9}")


def _plan(rid, with_render):
    d = reel_dir(rid)
    s = store()
    sums = Checksums()
    items = plan(d, s.list(prefix(d)), sums, with_render=with_render)
    sums.save()
    return d, s, sums, items


def cmd_status(args):
    pos, _ = flags(args)
    if len(pos) != 1:
        die("usage: npm run assets -- status <id>")
    d, s, _, items = _plan(pos[0], with_render=True)
    label = {"same": "in sync", "local-only": "local only → push", "remote-only": "bucket only → pull",
             "differs": "DIFFERS (pull/push --force)"}
    if not items:
        say(f"No media for {pos[0]} locally or in {s.describe()}.")
    for it in items:
        say(f"  {it.name[len(prefix(d)):]:<44} {human(it.size):>9}  {label[it.state]}")


def cmd_pull(args, quiet_when_nothing=False):
    pos, opts = flags(args)
    if len(pos) != 1:
        die("usage: npm run assets -- pull <id> [--force]")
    rid = pos[0]
    d, s, sums, items = _plan(rid, with_render=False)
    todo = [i for i in items if i.state == "remote-only" or (i.state == "differs" and opts.get("force"))]
    conflicts = [i for i in items if i.state == "differs" and not opts.get("force")]
    if not todo and quiet_when_nothing and not conflicts:
        say(f"  media for {rid}: up to date with {s.describe()}")
        return
    total = sum(i.size for i in todo)
    say(f"  {len(todo)} file(s) to download from {s.describe()} ({human(total)})" if todo else f"  nothing to download from {s.describe()}")
    for i in todo:
        t = time.time()
        i.path.parent.mkdir(parents=True, exist_ok=True)
        s.download(i.name, i.path)
        sums.get(i.path)
        say(f"  ↓ {i.name[len(prefix(d)):]:<44} {human(i.size):>9}  {time.time() - t:.1f}s")
    sums.save()
    for i in conflicts:
        say(f"  ⚠ {i.name[len(prefix(d)):]} differs from the bucket: kept the local file (pull --force to replace it)")


def cmd_push(args):
    pos, opts = flags(args)
    if len(pos) != 1:
        die("usage: npm run assets -- push <id> [--force]")
    rid = pos[0]
    d, s, sums, items = _plan(rid, with_render=True)
    # The render is derived output: a newer local render always replaces the one in the bucket.
    todo = [i for i in items if i.state == "local-only" or (i.state == "differs" and (opts.get("force") or "/renders/" in i.name))]
    conflicts = [i for i in items if i.state == "differs" and i not in todo]
    total = sum(i.size for i in todo)
    say(f"  {len(todo)} file(s) to upload to {s.describe()} ({human(total)})" if todo else f"  nothing to upload to {s.describe()}")
    for i in todo:
        t = time.time()
        s.upload(i.path, i.name, i.md5, replace=i.generation if i.state == "differs" else None)
        say(f"  ↑ {i.name[len(prefix(d)):]:<44} {human(i.size):>9}  {time.time() - t:.1f}s")
    for i in conflicts:
        say(f"  ⚠ {i.name[len(prefix(d)):]} differs from the bucket: left the bucket's copy (push --force to replace it)")
    skipped = [f for folder in ("takes", "vo", "broll") if (d / folder).is_dir()
               for f in (d / folder).iterdir() if "_placeholder" in f.name]
    if skipped:
        say(f"  ({len(skipped)} placeholder file(s) not uploaded)")


def cmd_link(args):
    pos, opts = flags(args)
    if not pos:
        die("usage: npm run assets -- link <id> [<file under reels/<id>/, e.g. takes/hook_1.mov>] [--hours N]")
    rid = pos[0]
    rel = pos[1] if len(pos) > 1 else f"renders/{rid}_final.mp4"
    hours = int(opts.get("hours") or 12)
    if not 1 <= hours <= 48:
        die("--hours must be between 1 and 48 (links are kept short on purpose: anyone with one can view the file)")
    say(store().signed_url(prefix(reel_dir(rid)) + rel, hours))
    say(f"  private link, valid {hours} h. Anyone with it can view the file until then.")


def cmd_configured(args):
    """Exit 0 if a bucket is configured, 1 if not (for other scripts; prints nothing)."""
    sys.exit(0 if configured(load_config()) else 1)


COMMANDS = {"configured": cmd_configured, "check": cmd_check, "ls": cmd_ls, "status": cmd_status, "pull": cmd_pull, "push": cmd_push, "link": cmd_link}

if __name__ == "__main__":
    if len(sys.argv) < 2 or sys.argv[1] not in COMMANDS:
        print(__doc__)
        sys.exit(0 if len(sys.argv) < 2 else 1)
    try:
        if sys.argv[1] == "pull" and "--auto" in sys.argv:
            cmd_pull([a for a in sys.argv[2:] if a != "--auto"], quiet_when_nothing=True)
        else:
            COMMANDS[sys.argv[1]](sys.argv[2:])
    except StoreError as e:
        die(str(e))
