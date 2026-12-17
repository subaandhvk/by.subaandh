#!/usr/bin/env python3
"""Tracker numbers for reels: calculated from the live tracker every time, never typed by hand.

    npm run numbers -- inspect                  tabs and column names in the sheet (to fill the layout)
    npm run numbers -- catalog                  every metric: id, public/private, what it needs
    npm run numbers -- suggest "<title>" | <id> metrics that match a video title (public values shown)
    npm run numbers -- show <metric> …          calculate and print metrics with all their variants
    npm run numbers -- resolve <id>             calculate every [[metric]] in reels/<id>/reel.json
                                                → reels/<id>/numbers.json (+ data/<metric>.csv for charts)
    npm run numbers -- approve <id> <metric>    the owner approves a private figure for this post
                                                (also recorded in live/status.md)

`npm run build` runs `resolve` itself, so the numbers are recalculated on every build (add --frozen to skip).
"""
import datetime as dt
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fmt  # noqa: E402
from metrics import Ctx, MetricError, REGISTRY, compute, concrete_ids, lookup, suggest  # noqa: E402
from source import ROOT, TrackerError, load_config, open_source  # noqa: E402

TOKEN = re.compile(r"\[\[([A-Za-z0-9_.\-]+)\]\]")
STATUS = ROOT / "live" / "status.md"
STALE_DAYS = 14


def say(*a):
    print(*a, flush=True)


def die(msg):
    print(f"\n✖ {msg}", file=sys.stderr, flush=True)
    sys.exit(1)


def ctx():
    cfg = load_config()
    return Ctx(cfg, open_source(cfg))


def reel_dir(rid):
    d = ROOT / "reels" / rid
    if not (d / "reel.json").exists():
        die(f"reels/{rid}/reel.json not found")
    return d


def fingerprint(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


def today():
    return dt.date.today()


# ---------------------------------------------------------------- commands
def cmd_inspect(args):
    cfg = load_config()
    src = open_source(cfg)
    tabs = src.tabs()
    say(f"Source: {src.describe()} · {len(tabs)} tab(s)\n")
    data = src.read(tabs)
    for t in tabs:
        rows = data.get(t, [])
        say(f"'{t}'  ({max(len(rows) - 1, 0)} rows under the header)")
        for n, row in enumerate(rows[:3], start=1):
            # Text cells are shown (they are usually headers); numbers and dates are not printed.
            cells = [("·" if c in ("", None) else f"<{type(c).__name__}>" if not isinstance(c, str) else
                      ("<number>" if re.fullmatch(r"[-€$£₹\d.,\s()%]+", c) else c)) for c in row]
            say(f"  row {n}: " + " | ".join(cells))
        say("")
    say("Fill live/tracker.json → layout with these tab and column names, then: npm run numbers -- catalog")


def cmd_catalog(args):
    cfg = load_config()
    say("Use in reel.json as [[id]] or [[id.variant]]. Private figures need approval per post.\n")
    for mdef in REGISTRY:
        say(f"  {mdef.example:<18} {'public ' if mdef.public else 'PRIVATE'}  {mdef.label_for(lookup(mdef.example)[1])}")
        say(f"  {'':<18}          needs: {', '.join(mdef.needs)}" + (f" · {mdef.note}" if mdef.note else ""))
    groups = ((cfg.get("layout") or {}).get("transactions") or {}).get("groups") or {}
    say(f"\nFamilies: crossed_<N>k (any threshold); total_/last12m_/by_year_<group> for groups: "
        f"{', '.join(groups) or 'none set'}")


def _value_line(c, mid):
    try:
        _, _, r = compute(c, mid)
    except (MetricError, TrackerError) as e:
        return f"(not calculated: {e})"
    extra = ", ".join(f"{k} {v}" for k, v in list(r.variants.items())[:4])
    return f"{r.display or '(chart data)'}" + (f"  [{extra}]" if extra else "") + (f"  as of {fmt.day_mon_year(r.as_of)}" if r.as_of else "")


def cmd_suggest(args):
    if not args:
        die('usage: npm run numbers -- suggest "<video title>" | <reel id>')
    arg = " ".join(args)
    title = arg
    if (ROOT / "reels" / arg / "reel.json").exists():
        title = json.loads((ROOT / "reels" / arg / "reel.json").read_text(encoding="utf8")).get("title") or ""
    cfg = load_config()
    hits = suggest(title, cfg)
    say(f'Title: "{title}"\n')
    if not hits:
        say("No metric matches this title. See: npm run numbers -- catalog")
        return
    c = None
    try:
        c = Ctx(cfg, open_source(cfg))
    except TrackerError as e:
        say(f"(values not shown: {e})\n")
    for mid, mdef, m, words in hits:
        tag = "public " if mdef.public else "PRIVATE"
        val = (_value_line(c, mid) if c else "") if mdef.public else "needs the owner's approval for this post before use"
        say(f"  [[{mid}]]  {tag}  {mdef.label_for(m)}\n      matched: {', '.join(words)}\n      {val}")


def cmd_show(args):
    if not args:
        die("usage: npm run numbers -- show <metric> [<metric> …]")
    c = ctx()
    for mid in args:
        try:
            mdef, m, r = compute(c, mid)
        except (MetricError, TrackerError) as e:
            say(f"[[{mid}]]  ✖ {e}")
            continue
        say(f"[[{mid}]]  {'public' if mdef.public else 'PRIVATE (needs approval per post)'} · {mdef.label_for(m)}"
            + (f" · as of {fmt.day_mon_year(r.as_of)}" if r.as_of else ""))
        if r.display:
            say(f"  [[{mid}]] = {r.display}")
        for k, v in r.variants.items():
            say(f"  [[{mid}.{k}]] = {v}")


def cmd_resolve(args):
    if len(args) != 1:
        die("usage: npm run numbers -- resolve <reel id>")
    rid = args[0]
    d = reel_dir(rid)
    text = (d / "reel.json").read_text(encoding="utf8")
    ids = sorted({t.split(".", 1)[0] for t in TOKEN.findall(text)})
    out_file = d / "numbers.json"
    if not ids:
        say(f"reels/{rid}/reel.json has no [[…]] numbers.")
        return
    try:
        c = ctx()
    except TrackerError as e:
        die(str(e))
    old = json.loads(out_file.read_text(encoding="utf8")) if out_file.exists() else {}
    approvals = old.get("approvals", {})
    metrics, errors = {}, []
    for mid in ids:
        try:
            mdef, m, r = compute(c, mid)
        except (MetricError, TrackerError) as e:
            errors.append(f"[[{mid}]]: {e}")
            continue
        entry = {"label": mdef.label_for(m), "public": mdef.public, "value": r.value, "display": r.display,
                 "variants": r.variants, "as_of": fmt.iso(r.as_of), "fingerprint": fingerprint(r.value)}
        if r.csv:
            header, rows = r.csv
            (d / "data").mkdir(exist_ok=True)
            csv_path = d / "data" / f"{mid}.csv"
            csv_path.write_text(",".join(header) + "\n" + "".join(",".join(map(str, row)) + "\n" for row in rows), encoding="utf8")
            entry["display"] = f"data/{mid}.csv"
        a = approvals.get(mid)
        if not mdef.public:
            entry["approved"] = bool(a and a.get("fingerprint") == entry["fingerprint"])
            if a and not entry["approved"]:
                say(f"⚠  [[{mid}]] changed since it was approved on {a.get('date')} ({a.get('display')} → {r.display}): approval dropped.")
                approvals.pop(mid)
        metrics[mid] = entry
    if errors:
        die("could not calculate:\n  • " + "\n  • ".join(errors))

    as_of = max((m["as_of"] for m in metrics.values() if m["as_of"]), default=None)
    doc = {"_note": "Written by `npm run numbers -- resolve`. Do not edit: change the tracker, then rebuild.",
           "source": c.source.describe(), "as_of": as_of, "metrics": metrics, "approvals": approvals}
    same = old and {k: v for k, v in old.items() if k != "calculated_on"} == doc
    doc["calculated_on"] = old.get("calculated_on") if same else today().isoformat()
    if not same:
        out_file.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n", encoding="utf8")

    say(f"  {len(metrics)} metric(s) from {doc['source']}" + (f", tracker as of {as_of}" if as_of else "") +
        ("" if same else f" → reels/{rid}/numbers.json"))
    for mid, e in metrics.items():
        state = "public" if e["public"] else ("approved" if e["approved"] else "PRIVATE: needs approval")
        say(f"  [[{mid}]] {e['display'] or ''}  ({state})")
    if as_of and (today() - dt.date.fromisoformat(as_of)).days > STALE_DAYS:
        say(f"⚠  The tracker's latest figure is from {as_of}, more than {STALE_DAYS} days ago. Update the tracker if that is not intended.")


def cmd_approve(args):
    if len(args) != 2:
        die("usage: npm run numbers -- approve <reel id> <metric>   (only on the owner's explicit approval)")
    rid, mid = args
    d = reel_dir(rid)
    f = d / "numbers.json"
    if not f.exists():
        die(f"reels/{rid}/numbers.json is missing: run npm run numbers -- resolve {rid} first")
    doc = json.loads(f.read_text(encoding="utf8"))
    e = doc["metrics"].get(mid)
    if not e:
        die(f"[[{mid}]] is not used in reels/{rid}/reel.json (or not resolved yet)")
    if e["public"]:
        say(f"[[{mid}]] is public: no approval needed.")
        return
    if e.get("approved"):
        say(f"[[{mid}]] is already approved for {rid} at this value.")
        return
    title = json.loads((d / "reel.json").read_text(encoding="utf8")).get("title") or rid
    shown = e["display"] if not e["display"].startswith("data/") else (", ".join(f"{k} {v}" for k, v in e["variants"].items() if not k.endswith(".label")))
    update_status(e["label"], shown, title, rid)
    doc["approvals"][mid] = {"fingerprint": e["fingerprint"], "display": shown, "date": today().isoformat(), "post": title}
    e["approved"] = True
    f.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n", encoding="utf8")
    say(f"✔ [[{mid}]] approved for \"{title}\": {shown}\n  Recorded in reels/{rid}/numbers.json and live/status.md.")


# ---------------------------------------------------------------- live/status.md
def update_status(label, shown, title, rid, path=STATUS, day=None):
    """Add the approval under '### Approved for publishing' and bump 'Last updated'.
    Edits nothing if either anchor is missing."""
    day = (day or today()).isoformat()
    if not path.exists():
        die(f"{path} is missing")
    lines = path.read_text(encoding="utf8").split("\n")
    try:
        h = next(i for i, l in enumerate(lines) if l.strip().lower() == "### approved for publishing")
        u = next(i for i, l in enumerate(lines) if l.startswith("Last updated:"))
    except StopIteration:
        die(f"{path.name}: expected '### Approved for publishing' and 'Last updated:'. Not edited.")
    lines[u] = f"Last updated: {day}"
    end = h + 1
    while end < len(lines) and not lines[end].startswith("#"):
        end += 1
    block = [l for l in lines[h + 1:end] if l.strip().lower() != "- none yet"]
    while block and block[-1].strip() == "":
        block.pop()
    block += [f"- {label}: {shown}. Post: \"{title}\" (reels/{rid}), approved {day}"]
    lines[h + 1:end] = block
    path.write_text("\n".join(lines), encoding="utf8")


COMMANDS = {"inspect": cmd_inspect, "catalog": cmd_catalog, "suggest": cmd_suggest, "show": cmd_show,
            "resolve": cmd_resolve, "approve": cmd_approve}

if __name__ == "__main__":
    if len(sys.argv) < 2 or sys.argv[1] not in COMMANDS:
        print(__doc__)
        sys.exit(0 if len(sys.argv) < 2 else 1)
    try:
        COMMANDS[sys.argv[1]](sys.argv[2:])
    except (TrackerError, MetricError) as e:
        die(str(e))
