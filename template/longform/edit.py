"""Long-form cut logic: transcript → sentences → automatic cuts → edit.md (editable) → kept intervals.
Pure functions, no I/O except the text of edit.md. Times are seconds in the source file.

Automatic decisions (all visible in edit.md, all reversible there):
  filler words (um, uh, …)          removed inside the sentence, shown as ~~um~~
  pauses longer than MAX_PAUSE      shortened to KEEP_PAUSE
  retakes                           a sentence followed by a near-identical one: the earlier is unticked
  false starts                      a short sentence that the next one starts with: unticked
  repeated phrases                  "so the, so the second part": the first copy (2–4 words) is struck out
"""
import difflib
import math
import re
from dataclasses import dataclass, field

FILLERS = {"um", "umm", "uh", "uhh", "uhm", "erm", "er", "ah", "ahh", "hmm", "hm", "mm", "mhm", "eh"}
PAD_IN, PAD_OUT = 0.08, 0.14        # room kept before the first and after the last word of a stretch
CUT_PAD = 0.04                       # room kept either side of a removed filler
MAX_PAUSE, KEEP_PAUSE = 0.70, 0.35   # pauses longer than MAX are shortened to KEEP
SENTENCE_GAP = 1.2                   # a pause this long ends a sentence even without punctuation
RETAKE_RATIO = 0.75                  # similarity above which two neighbouring sentences are the same line
FORMAT_VERSION = 1


def norm(w):
    return re.sub(r"[^\w'%€$£]", "", str(w).lower()).strip("'")


def is_filler(w):
    return norm(w) in FILLERS


def dropped(w):
    """A word that is cut out of a kept line: a filler, or the first copy of a repeated phrase."""
    return is_filler(w["word"]) or bool(w.get("cut"))


@dataclass
class Sentence:
    id: int
    file: int                       # index into the episode's camera files
    words: list                     # [{word, start, end}]
    keep: bool = True
    reason: str = ""                # why it was unticked automatically
    chapter: str = None             # a chapter starts at this sentence
    cards: list = field(default_factory=list)   # "> card: …" lower thirds under this line
    broll: str = None               # "> broll: file [@ word] [5s]" cutaway for this line
    pops: list = field(default_factory=list)    # "> pop: text [@ word]" keyword pop-ups
    notes: list = field(default_factory=list)   # "> note: text [@ word] [5s]" small line, top right
    pause: float = 0.0              # "> pause: 1.0" keeps up to this much of the natural pause after the line
    layout: str = None              # "> layout: pip|full|graphic" from this line on (graphic: graphics, no square)
    blur: bool = False              # "> blur: on" blurs the background behind the speaker for this line
    split: bool = False             # "> split: here" starts a new render part at this line (less memory per part)
    order: int = None               # position of the line in edit.md (None: transcript order)

    @property
    def start(self):
        return self.words[0]["start"]

    @property
    def end(self):
        return self.words[-1]["end"]

    def text(self, strike_fillers=True):
        out = []
        for w in self.words:
            t = str(w["word"]).strip()
            out.append(f"~~{t}~~" if strike_fillers and dropped(w) else t)
        return " ".join(out)

    def spoken(self):
        return [norm(w["word"]) for w in self.words if not dropped(w) and norm(w["word"])]


# ---------------------------------------------------------------- sentences and automatic cuts
def split_sentences(files_words):
    """[[words of file 0], [words of file 1], …] → [Sentence], numbered from 1 across files."""
    out, n = [], 0
    for fi, words in enumerate(files_words):
        cur = []
        for i, w in enumerate(words):
            if w.get("start") is None or w.get("end") is None:
                continue
            cur.append(w)
            nxt = next((x for x in words[i + 1:] if x.get("start") is not None), None)
            ends = str(w["word"]).rstrip().endswith((".", "?", "!"))
            gap = nxt is not None and nxt["start"] - w["end"] >= SENTENCE_GAP
            if ends or gap or nxt is None:
                n += 1
                out.append(Sentence(n, fi, cur))
                cur = []
    return out


def mark_repeats(s, sizes=(4, 3, 2)):
    """Strike the first copy of a 2–4 word phrase said twice in a row inside one line ("so the, so the second").
    Single repeated words are left alone: "that that" can be correct English."""
    toks = [norm(w["word"]) for w in s.words]
    i = 0
    while i < len(toks):
        for n in sizes:
            a, b = toks[i:i + n], toks[i + n:i + 2 * n]
            if len(a) == n and a == b and all(a):
                for w in s.words[i:i + n]:
                    w["cut"] = "repeat"
                i += n - 1
                break
        i += 1
    return s


def mark_retakes(sentences):
    """Untick an earlier sentence when the next one says the same thing again, or starts the same way and goes on.
    Also strikes repeated phrases inside each line (mark_repeats)."""
    for s in sentences:
        mark_repeats(s)
    for a, b in zip(sentences, sentences[1:]):
        if a.file != b.file:
            continue
        wa, wb = a.spoken(), b.spoken()
        if not wa:
            a.keep, a.reason = False, "only fillers"
            continue
        if len(wa) >= 3 and difflib.SequenceMatcher(None, wa, wb).ratio() >= RETAKE_RATIO:
            a.keep, a.reason = False, "retake: said again in the next line"
        elif 2 <= len(wa) < len(wb) and wb[:len(wa)] == wa:
            a.keep, a.reason = False, "false start: the next line starts the same way"
    if sentences and not sentences[-1].spoken():
        sentences[-1].keep, sentences[-1].reason = False, "only fillers"
    return sentences


def intervals(sentences, fps=30, max_pause=MAX_PAUSE, keep_pause=KEEP_PAUSE):
    """Kept stretches per file: {file: [(start, end), …]}, snapped to frames.

    Walks every word in order. A filler or an unticked line always ends the current stretch (so a filler is cut
    even with no pause around it); a pause longer than MAX_PAUSE ends it too, keeping KEEP_PAUSE of the silence.
    """
    pad = {"edge": (PAD_IN, PAD_OUT), "filler": (CUT_PAD, CUT_PAD), "pause": (keep_pause / 2, keep_pause / 2)}
    out = {}
    for fi in sorted({s.file for s in sentences}):
        spans, cur, why = [], None, "edge"

        def close(reason):
            cur[1] += pad[reason][1]
            spans.append(cur)
        held = 0.0                                  # "> pause:" asked for after the previous kept line
        for s in (x for x in sentences if x.file == fi):
            for wi, w in enumerate(s.words):
                if not s.keep or dropped(w):
                    if cur:
                        close("edge" if not s.keep else "filler")
                        cur = None
                    why = "edge" if not s.keep else "filler"
                    continue
                limit = max(max_pause, held) if wi == 0 or not s.words[:wi] else max_pause
                if cur is not None and w["start"] - cur[1] > limit:
                    keep = max(keep_pause, held)
                    pad["held"] = (keep / 2, keep / 2)
                    close("held" if held > keep_pause else "pause")
                    cur, why = None, ("held" if held > keep_pause else "pause")
                if cur is None:
                    cur = [max(0.0, w["start"] - pad[why][0]), w["end"]]
                else:
                    cur[1] = max(cur[1], w["end"])
                held = 0.0
            if s.keep:
                held = s.pause
        if cur:
            close("edge")
        if spans:
            out[fi] = snap(spans, fps)
    return out


def snap(spans, fps):
    """Round to whole frames and merge overlaps, so video and audio cut at exactly the same instants."""
    res = []
    for a, b in spans:
        fa, fb = math.floor(a * fps), math.ceil(b * fps)
        if res and fa <= res[-1][1]:
            res[-1][1] = max(res[-1][1], fb)
        elif fb > fa:
            res.append([fa, fb])
    return [(fa / fps, fb / fps) for fa, fb in res]


def remap(t, spans_by_file, offsets):
    """Source time t in file fi → output time, or None if t falls in a cut. offsets[fi] = output start of file fi."""
    fi, t = t
    acc = offsets.get(fi)
    if acc is None:
        return None
    for a, b in spans_by_file.get(fi, []):
        if a <= t < b:
            return acc + (t - a)
        acc += b - a
    return None


def file_offsets(spans_by_file, n_files):
    offs, acc = {}, 0.0
    for fi in range(n_files):
        if spans_by_file.get(fi):
            offs[fi] = acc
            acc += sum(b - a for a, b in spans_by_file[fi])
    return offs, acc


# ---------------------------------------------------------------- edit.md
def ts(t):
    t = max(0.0, t)
    h, r = divmod(t, 3600)
    m, s = divmod(r, 60)
    return f"{int(h)}:{int(m):02d}:{s:04.1f}" if h else f"{int(m):02d}:{s:04.1f}"


def render_md(title, sentences, files, stats):
    L = [f"# {title}: edit", "",
         f"<!-- ft-longform v{FORMAT_VERSION}. Generated by `npm run long -- cut`; keep the <!-- s… --> tags. -->",
         "", "How to edit: untick `- [ ]` a line to cut it, tick `- [x]` to keep it. Start a chapter with a line",
         "`## Title` above the line where it begins (the first chapter starts at 0:00). Fillers in ~~strikethrough~~",
         "are removed automatically. Under a line, `> card: €12,400 invested` shows a lower third as it is said, and",
         "`> broll: tram.mov` (a file in broll/) covers that line with the clip while your voice continues.",
         "Add `@ word` to start a card, pop-up or b-roll on that word; `> pop: text` shows a keyword pop-up;",
         "`> pause: 1.0` keeps up to 1 s of the natural pause after a line; ~~strike~~ a word to cut it.",
         "Then: `npm run long -- render <id>`.", "",
         f"Source {ts(stats['source'])} · kept {ts(stats['kept'])} · {stats['cut_lines']} line(s) unticked automatically", ""]
    cur = None
    for s in sentences:
        if s.file != cur:
            cur = s.file
            L += ["", f"<!-- file {s.file}: {files[s.file]} -->"]
        if s.chapter:
            L += ["", f"## {s.chapter}"]
        box = "x" if s.keep else " "
        why = f" · {s.reason}" if s.reason else ""
        L.append(f"- [{box}] `{ts(s.start)}` {s.text()} <!-- s{s.id}{why} -->")
    return "\n".join(L) + "\n"


LINE = re.compile(r"^\s*-\s*\[([ xX])\].*<!--\s*s(\d+)\b")
NOTE_S = 4.0                      # how long a "> note:" stays without its own "5s"
CHAPTER = re.compile(r"^##\s+(.+?)\s*$")
MARKER = re.compile(r"^\s*>\s*(card|broll|pop|note|pause|layout|blur|split)\s*:\s*(.+?)\s*$", re.I)
TEXT = re.compile(r"^\s*-\s*\[[ xX]\]\s*`[^`]*`\s*(.*?)\s*<!--")


def apply_md(text, sentences):
    """Read the owner's ticks and chapter headings back from edit.md. Unknown or missing ids are errors."""
    by_id = {s.id: s for s in sentences}
    seen, pending, problems, last = set(), None, [], None
    for s in sentences:
        s.cards, s.broll, s.pops, s.notes, s.pause, s.layout, s.blur, s.split = [], None, [], [], 0.0, None, False, False
    for n, line in enumerate(text.splitlines(), 1):
        m = CHAPTER.match(line)
        if m:
            pending = m.group(1)
            continue
        m = MARKER.match(line)
        if m:
            if last is None:
                problems.append(f"line {n}: '> {m.group(1)}:' must come under a transcript line")
            elif m.group(1).lower() == "card":
                last.cards.append(m.group(2))
            elif m.group(1).lower() == "pop":
                last.pops.append(m.group(2))
            elif m.group(1).lower() == "note":
                last.notes.append(m.group(2))
            elif m.group(1).lower() == "layout":
                v = m.group(2).strip().lower()
                if v not in ("pip", "full", "graphic"):
                    problems.append(f"line {n}: '> layout:' is pip, full or graphic")
                else:
                    last.layout = v
            elif m.group(1).lower() == "split":
                last.split = True
            elif m.group(1).lower() == "blur":
                last.blur = m.group(2).strip().lower() not in ("off", "no", "false")
            elif m.group(1).lower() == "pause":
                try:
                    last.pause = min(3.0, max(0.0, float(m.group(2).rstrip("s"))))
                except ValueError:
                    problems.append(f"line {n}: '> pause:' needs seconds, e.g. 1.0")
            elif last.broll:
                problems.append(f"line {n}: s{last.id} already has a b-roll cutaway")
            else:
                last.broll = m.group(2)
            continue
        m = LINE.match(line)
        if not m:
            continue
        sid = int(m.group(2))
        if sid not in by_id:
            problems.append(f"line {n}: s{sid} is not in this transcript")
            continue
        s = by_id[sid]
        if sid in seen:
            problems.append(f"line {n}: s{sid} appears twice")
            continue
        s.keep = m.group(1).lower() == "x"
        s.chapter, pending = pending, None
        t = TEXT.match(line)
        if t:
            problems += strikes(s, t.group(1), n)
        s.order = len(seen)
        seen.add(sid)
        last = s
    missing = sorted(set(by_id) - seen)
    if missing:
        problems.append(f"{len(missing)} line(s) are missing from edit.md (e.g. s{missing[0]}); restore them or re-run cut")
    return problems


def sequence(sentences):
    """Play the lines in the order they stand in edit.md, so a line can be moved, even from another recording.

    Returns (sentences, sources): the lines regrouped into parts, each line's `file` now the index of its part,
    and sources[part] = the recording that part comes from. A part is a run of lines from one recording going
    forward in time; a line moved back in time or from another recording starts a new part. Unticked lines that
    fall outside a part are left out (a chapter heading on one moves to the next line). With edit.md in
    transcript order this gives one part per recording, exactly as before."""
    import dataclasses
    ordered = sorted(sentences, key=lambda s: (s.order if s.order is not None else math.inf, s.id))
    out, sources, cur, carry = [], [], None, None   # cur = [source, part index, end time]
    for s in ordered:
        fits = cur is not None and cur[0] == s.file and s.start >= cur[2] - 1e-6 and not (s.split and s.keep)
        if not fits and not s.keep:
            carry = carry or s.chapter
            continue
        if not fits:
            sources.append(s.file)
            cur = [s.file, len(sources) - 1, s.end]
        cur[2] = max(cur[2], s.end)
        t = dataclasses.replace(s, file=cur[1], chapter=s.chapter or carry)
        carry = None
        out.append(t)
    return out, sources


def strikes(s, text, n):
    """~~word~~ in a line cuts that word; a repeat struck automatically comes back if its ~~ are removed.
    Fillers are always cut. The words must otherwise be left as they are."""
    toks = text.split(" ") if text else []
    if len(toks) != len(s.words):
        return [f"line {n}: s{s.id}'s words were changed (only add or remove ~~ around whole words)"]
    for w, tok in zip(s.words, toks):
        struck = len(tok) > 4 and tok.startswith("~~") and tok.endswith("~~")
        if struck and not is_filler(w["word"]):
            w["cut"] = w.get("cut") or "owner"
        elif not struck:
            w.pop("cut", None)
    return []


def split_marker(value):
    """'text @ word 5s' → (text, anchor or None, seconds or None)."""
    dur = None
    m = re.search(r"\s+(\d+(?:\.\d+)?)s$", value)
    if m:
        dur, value = float(m.group(1)), value[:m.start()]
    text, _, anchor = value.partition(" @ ")
    return text.strip(), (anchor.strip() or None), dur


def anchor_word(s, anchor):
    """The first kept word of s where the anchor phrase starts (compared without punctuation), or None."""
    want = [norm(x) for x in anchor.split() if norm(x)]
    kept = [w for w in s.words if not dropped(w)]
    toks = [norm(w["word"]) for w in kept]
    for i in range(len(toks) - len(want) + 1):
        if want and toks[i:i + len(want)] == want:
            return kept[i]
    return None


# ---------------------------------------------------------------- outputs: chapters, captions
class AutoTitle(str):
    """The title of a chapter the edit adds itself (no heading in edit.md): listed for YouTube, no card on screen."""


def chapters(sentences, spans_by_file, offsets):
    """[(output time, title)], the first at 0:00 as YouTube requires. When the first heading starts later (a cold
    open before it), an "Intro" chapter (AutoTitle, no card) covers 0:00 and the heading keeps its own time."""
    out = []
    for i, s in enumerate(sentences):
        if not s.chapter:
            continue
        # The chapter starts at the first kept word at or after its heading.
        for t2 in sentences[i:]:
            if not t2.keep:
                continue
            w = next((w for w in t2.words if not dropped(w)), None)
            t = remap((t2.file, w["start"]), spans_by_file, offsets) if w else None
            if t is not None:
                out.append([t, s.chapter])
                break
    if out and out[0][0] > 1.0:
        out.insert(0, [0.0, AutoTitle("Intro")])
    elif out:
        out[0][0] = 0.0
    return [tuple(c) for c in out]


def overlays(sentences, spans_by_file, offsets, chs, st):
    """Cards and cutaways per recording, in that recording's output time (its rendered part starts at 0).
    Returns ({file: {"chapters": [(t, dur, n, title)], "cards": [(t, dur, text)], "cutaways": [(t, dur, file)]}}, notes)."""
    out, notes = {}, []
    part = lambda fi: out.setdefault(fi, {"chapters": [], "cards": [], "cutaways": [], "pops": [], "notes": [], "pip": [], "blur": []})
    local = lambda fi, t: remap((fi, t), spans_by_file, {fi: 0.0})
    part_len = {fi: sum(b - a for a, b in sp) for fi, sp in spans_by_file.items()}
    ends = sorted((offsets[fi], fi) for fi in offsets)
    if st["cards"]["chapter"]:
        for n, (t, title) in enumerate([c for c in chs if not isinstance(c[1], AutoTitle)], 1):
            fi = max((f for o, f in ends if o <= t + 1e-6), key=lambda f: offsets[f])
            lt = t - offsets[fi]
            out_d = min(st["cards"]["chapter_s"], part_len[fi] - lt)
            if out_d >= 0.5:
                part(fi)["chapters"].append((round(lt, 3), round(out_d, 3), n, title))
    cmin = st["cards"].get("cutaway_min_s", 0.0)
    # Layout: "full" (the camera) until a "> layout: pip|graphic" line, from its first word; per part, as local
    # spans. "pip" spans are every stretch where the graphics fill the frame; "hide" marks the ones without the
    # square ("graphic"). With a style that moves the square (pip.move_s), "moves" holds where the face shrinks
    # into the square ("in", at a pip span's start) and where it is full screen again ("out", at its end).
    mode, since = "full", None
    moving = st.get("pip", {}).get("move_s", 0) > 0
    hide, moves = {}, {}

    def close(end_file, end_t):
        fi, x = since
        y = end_t if end_file == fi else part_len[fi]
        part(fi)["pip"].append([x, y])
        if mode == "graphic":
            hide.setdefault(fi, []).append((round(x, 3), round(y, 3)))
        return fi, y
    for s in sentences:
        if not s.keep:
            continue
        kept = [w for w in s.words if not dropped(w)]
        a = next((local(s.file, w["start"]) for w in kept if local(s.file, w["start"]) is not None), None)
        if a is None:
            continue
        if s.layout and s.layout != mode:
            if mode != "full":
                fi, y = close(s.file, a)
                if mode == "pip" and s.layout == "full" and moving:
                    moves.setdefault(fi, []).append((round(y, 3), "out"))
            if mode == "full" and s.layout == "pip" and moving:
                moves.setdefault(s.file, []).append((round(a, 3), "in"))
            mode, since = s.layout, (s.file, a)
        if mode != "full" and since[0] != s.file:         # the layout carries on into the next part
            close(since[0], part_len[since[0]])
            since = (s.file, 0.0)
        if s.blur:
            b = next((local(s.file, max(w["start"], w["end"] - 1e-3)) for w in reversed(kept)
                      if local(s.file, max(w["start"], w["end"] - 1e-3)) is not None), a)
            part(s.file)["blur"].append((round(max(0.0, a - 0.1), 3), round(b - a + 0.35, 3)))
    if mode != "full" and since:
        close(since[0], part_len[since[0]])
    for fi, o in out.items():
        merged = []                                       # pip then graphic (or back) is one stretch of graphics
        for x, y in sorted((round(x, 3), round(y, 3)) for x, y in o["pip"]):
            if merged and x - merged[-1][1] < 1e-3:
                merged[-1][1] = y
            else:
                merged.append([x, y])
        o["pip"] = [(x, y) for x, y in merged if y - x > 0.05]
        if hide.get(fi):
            o["hide"] = [h for h in hide[fi] if h[1] - h[0] > 0.05]
        if moves.get(fi):
            o["moves"] = moves[fi]
    for s in sentences:
        if not s.keep or not (s.cards or s.broll or s.pops or s.notes):
            if not s.keep and (s.cards or s.broll or s.pops or s.notes):
                notes.append(f"s{s.id} is unticked: its card/b-roll is skipped")
            continue
        kept = [w for w in s.words if not dropped(w)]
        a = next((local(s.file, w["start"]) for w in kept if local(s.file, w["start"]) is not None), None)
        b = next((local(s.file, max(w["start"], w["end"] - 1e-3)) for w in reversed(kept)
                  if local(s.file, max(w["start"], w["end"] - 1e-3)) is not None), None)
        if a is None or b is None:
            continue

        def at(anchor):
            if not anchor:
                return a
            w = anchor_word(s, anchor)
            t = local(s.file, w["start"]) if w else None
            if t is None:
                notes.append(f's{s.id}: "@ {anchor}" is not a kept word of the line: shown from the line start')
                return a
            return t
        end_of = lambda t, d: round(min(d, part_len[s.file] - t), 3)
        for raw in s.cards:
            text, anchor, _ = split_marker(raw)
            t = at(anchor)
            part(s.file)["cards"].append((round(t, 3), end_of(t, st["cards"]["lower_s"]), text))
        for raw in s.pops:
            text, anchor, _ = split_marker(raw)
            t = at(anchor)
            part(s.file)["pops"].append((round(t, 3), end_of(t, st["cards"]["pop_s"]), text))
        for raw in s.notes:
            text, anchor, dur = split_marker(raw)
            t = at(anchor)
            part(s.file)["notes"].append((round(t, 3), end_of(t, dur or NOTE_S), text))
        if s.broll:
            name, anchor, dur = split_marker(s.broll)
            t = at(anchor)
            d = max(0.5, b - t + 0.15, cmin, dur or 0)
            part(s.file)["cutaways"].append((round(t, 3), end_of(t, d), name))
    # Each cutaway stays at least its minimum time: a later one that starts earlier waits until then; once the
    # earlier one has had its minimum, the later one takes over on its own word.
    cmin = st["cards"].get("cutaway_min_s", 0.0)
    for fi, o in out.items():
        cs = []
        for t, d, name in sorted(o["cutaways"]):
            if cs and t < cs[-1][0] + cs[-1][1] - 1e-6:
                pt, pd, pn = cs[-1]
                ready = pt + min(pd, max(cmin, 0.5))         # the previous one has had its minimum time here
                if t >= ready - 1e-6:
                    cs[-1] = (pt, round(t - pt, 3), pn)       # it gives way on the word
                else:
                    notes.append(f"{name}: starts {ready - t:.1f}s after its word, after the previous graphic's minimum time")
                    d, t = max(0.5, cmin, d - (ready - t)), ready
                    cs[-1] = (pt, round(t - pt, 3), pn)
            cs.append((round(t, 3), round(min(d, part_len[fi] - t), 3), name))
        o["cutaways"] = [c for c in cs if c[1] >= 0.5]
    # In the picture-in-picture layout a graphic is always on screen: each one holds until the next starts, and a
    # part that begins inside the layout carries the previous part's last graphic on, from where it had got to.
    last = None                                           # (name, seconds into the clip at the part's end)
    for fi in sorted(out, key=lambda f: offsets.get(f, 0)):
        o = out[fi]
        cs = [list(c) + [0.0] for c in o["cutaways"]]
        for x, y in o["pip"]:
            inside = [c for c in cs if x - 1e-6 <= c[0] < y]
            if last and (not inside or inside[0][0] > x + 0.05) and not any(c[0] <= x < c[0] + c[1] for c in cs):
                first = inside[0][0] if inside else y
                cs.append([x, first - x, last[0], last[1]])
                cs.sort()
                inside = [c for c in cs if x - 1e-6 <= c[0] < y]
            for c, nxt_c in zip(inside, inside[1:] + [None]):
                end = nxt_c[0] if nxt_c else y
                if c[0] + c[1] < end:
                    c[1] = end - c[0]
            if inside and inside[0][0] > x + 0.05:
                notes.append(f"part {fi}: {inside[0][0] - x:.1f}s of the square layout without a graphic (add a > broll:)")
            elif not inside and not last:
                notes.append(f"part {fi}: square layout without any graphic")
        o["cutaways"] = [(round(c[0], 3), round(c[1], 3), c[2]) + ((round(c[3], 3),) if c[3] else ()) for c in cs]
        if o["cutaways"]:
            t, d, name = o["cutaways"][-1][:3]
            skip = o["cutaways"][-1][3] if len(o["cutaways"][-1]) > 3 else 0.0
            ends_at = t + d
            last = (name, skip + d) if ends_at >= part_len[fi] - 0.05 else None
        elif not o["pip"]:
            last = None
    # Pop-ups belong on the face: one ends where a graphic cutaway, a chapter card or the next pop-up begins (one
    # thing in that spot at a time), and is dropped if it would be too short.
    for fi, o in out.items():
        pops = []
        mine = sorted(o["pops"])
        for n, (t, d, text) in enumerate(mine):
            blocks = [(ct, cd) for ct, cd, *_ in o["cutaways"]] + [(ca, cd) for ca, cd, _, _ in o["chapters"]]
            for ct, cd in blocks:
                if ct <= t < ct + cd:
                    d = 0
                elif t < ct < t + d:
                    d = ct - t
            if n + 1 < len(mine) and mine[n + 1][0] < t + d:
                d = mine[n + 1][0] - t - 0.05
            if d >= 0.8:
                pops.append((t, round(d, 3), text))
            else:
                notes.append(f'pop-up "{text}" falls on a graphic or chapter card: left out')
        o["pops"] = pops
    # One thing at a time: a lower third that would start during a chapter card waits until the card has gone.
    for fi, o in out.items():
        moved = []
        for a, d, text in o["cards"]:
            for ca, cd, _, _ in o["chapters"]:
                if ca <= a < ca + cd:
                    shift = ca + cd + 0.2 - a
                    a, d = a + shift, d
            moved.append((round(a, 3), round(min(d, part_len[fi] - a), 3), text))
        o["cards"] = [c for c in moved if c[1] >= 0.5]
    if st["cards"].get("note_pos", "top_right") != "top_right":    # only then: other episodes keep their cache keys
        for o in out.values():
            if o["notes"]:
                o["note_pos"] = st["cards"]["note_pos"]
    return out, notes


def layout_notes(ovs, offsets, total, st):
    """Reminders from the style's rhythm (pip.full_every_s, pip.end_clear_s), in episode time."""
    q = st.get("pip", {})
    notes, ts_ = [], lambda t: f"{int(t // 60)}:{t % 60:04.1f}"
    runs = []                                             # graphics stretches, joined across parts
    for fi in sorted(ovs, key=lambda f: offsets.get(f, 0)):
        for x, y in ovs[fi].get("pip", []):
            a, b = offsets.get(fi, 0) + x, offsets.get(fi, 0) + y
            if runs and a - runs[-1][1] < 0.05:
                runs[-1][1] = b
            else:
                runs.append([a, b])
    every = q.get("full_every_s", 0)
    for a, b in runs:
        if every and b - a > every:
            notes.append(f"graphics run {ts_(a)}–{ts_(b)} ({b - a:.0f} s) without the full-screen face: add a "
                         f"'> layout: full' line for 3–5 s at a chapter or key line (style: at most every {every:.0f} s)")
    end = q.get("end_clear_s", 0)
    if end and total > end:
        if runs and runs[-1][1] > total - 0.5:
            notes.append("the episode ends on graphics: put the closing line on the full-screen face ('> layout: full')")
        zone = total - end
        for fi, o in ovs.items():
            off = offsets.get(fi, 0)
            items = ([("card", t, d, x) for t, d, x in o.get("cards", [])] + [("pop-up", t, d, x) for t, d, x in o.get("pops", [])]
                     + [("graphic", c[0], c[1], c[2]) for c in o.get("cutaways", [])])
            for kind, t, d, what in items:
                if off + t + d > zone + 0.05:
                    notes.append(f'{kind} "{what}" at {ts_(off + t)} reaches into the last {end:.0f} s, where YouTube\'s end screen goes')
    return notes


def chapter_problems(chs, total):
    if not chs:
        return []
    p = []
    if len(chs) < 3:
        p.append("YouTube shows chapters only with at least 3 of them")
    for (t, title), nxt in zip(chs, chs[1:] + [(total, None)]):
        if nxt[0] - t < 10:
            p.append(f'chapter "{title}" is shorter than 10 s (YouTube needs ≥ 10 s each)')
    return p


def youtube_chapters(chs):
    def yt(t):
        h, r = divmod(int(t), 3600)
        m, s = divmod(r, 60)
        return f"{h}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"
    return "\n".join(f"{yt(t)} {title}" for t, title in chs) + ("\n" if chs else "")


def captions(sentences, spans_by_file, offsets, max_chars=42, max_words=8):
    """SRT cues from the kept words, at output times."""
    cues, cur = [], []

    def flush():
        if cur:
            cues.append((cur[0][1], cur[-1][2], " ".join(w for w, _, _ in cur)))
            cur.clear()
    for s in sentences:
        if not s.keep:
            continue
        for w in s.words:
            if dropped(w):
                continue
            a = remap((s.file, w["start"]), spans_by_file, offsets)
            b = remap((s.file, max(w["start"], w["end"] - 1e-3)), spans_by_file, offsets)
            if a is None or b is None:
                continue
            word = str(w["word"]).strip()
            if cur and (len(" ".join(x for x, _, _ in cur)) + 1 + len(word) > max_chars or len(cur) >= max_words or a - cur[-1][2] > 0.8):
                flush()
            cur.append((word, a, b))
            if word.endswith((".", "?", "!")):
                flush()
        flush()

    def srt_t(t):
        ms = int(round(t * 1000))
        h, ms = divmod(ms, 3600000)
        m, ms = divmod(ms, 60000)
        s, ms = divmod(ms, 1000)
        return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"
    out = []
    for i, (a, b, text) in enumerate(cues, 1):
        nxt = cues[i][0] if i < len(cues) else b + 1
        out.append(f"{i}\n{srt_t(a)} --> {srt_t(min(b + 0.3, nxt))}\n{text}\n")
    return "\n".join(out)


def stats(sentences, spans_by_file, file_durations):
    return {"source": sum(file_durations), "kept": sum(b - a for sp in spans_by_file.values() for a, b in sp),
            "cut_lines": sum(1 for s in sentences if not s.keep)}
