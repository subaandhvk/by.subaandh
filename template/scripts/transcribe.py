#!/usr/bin/env python3
"""
Transcribe takes/ and vo/ with whisperx (word timestamps), match every scripted line to the
best recording, drop fillers, and write build/transcript.json.

    python template/scripts/transcribe.py <reel>/build/jobs.json

jobs.json (written by build.mjs):
  { "out": "...transcript.json", "cache": "...build/cache/whisper",
    "model": "small.en", "lines": [ {"key","text","kind":"take"|"vo","files":[...]} ] }

Output per line key:
  file, score, segments [[start,end],...] (seconds in the source file, fillers cut out),
  duration (kept length), words [{text,start,end}] retimed to the kept audio (t=0 = clip start).
"""
import difflib
import hashlib
import json
import os
import re
import sys

FILLERS = {"um", "umm", "uh", "uhh", "uhm", "erm", "er", "ah", "ahh", "hmm", "hm", "mm", "mhm", "eh"}
PAD_IN, PAD_OUT = 0.08, 0.14       # breathing room around a line
CUT_PAD = 0.04                      # room left either side of a removed filler
MAX_PAUSE, KEEP_PAUSE = 0.70, 0.35  # pauses longer than MAX are shortened to KEEP
FILLER_PROMPT = "Umm, so, uh, I think, like, hmm. Okay, here's the thing."


def norm(tok):
    t = tok.lower().replace(",", "").replace("’", "'")
    return re.sub(r"[^\w%€$£'.]", "", t).strip(".'")


ONES = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen "
                                   "fifteen sixteen seventeen eighteen nineteen".split())}
TENS = {w: 10 * (i + 2) for i, w in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split())}
SCALES = {"hundred": 100, "thousand": 1000, "million": 1_000_000, "k": 1000}


def canon(raw_tokens):
    """Comparable token stream: lower-case, hyphens split, '%' → 'percent', currency dropped,
    number words → digits ('twenty five' → '25', 'twelve thousand four hundred' → '12400')."""
    toks = []
    for t in raw_tokens:
        t = t.lower().replace("’", "'")
        for part in re.split(r"[-–—/]", t):
            n = re.sub(r"[^\w%.']", "", part.replace(",", "")).strip(".'")
            n = n.replace("€", "").replace("$", "").replace("£", "")
            if not n:
                continue
            if n.endswith("%"):
                toks += [n[:-1], "percent"] if n[:-1] else ["percent"]
            elif n in ("euros", "euro", "dollars", "dollar", "pounds"):
                toks.append("euro")
            else:
                toks.append(n)
    out, cur, total = [], None, 0
    for t in toks + [None]:
        if t is not None and (t in ONES or t in TENS or (t in SCALES and (cur is not None or total))):
            if t in ONES:
                cur = (cur or 0) + ONES[t]
            elif t in TENS:
                cur = (cur or 0) + TENS[t]
            elif t == "hundred":
                cur = (cur or 1) * 100
            else:
                total += (cur or 1) * SCALES[t]
                cur = 0
            continue
        if cur is not None or total:
            out.append(str(total + (cur or 0)))
            cur, total = None, 0
        if t is not None:
            out.append(t)
    return out


# ---------------------------------------------------------------- transcription
_model = None
_align = None


def _whisperx():
    try:
        import whisperx  # noqa
        return whisperx
    except Exception:
        return None


def _cached(model_name):
    """True when the whisper model is already on disk: then it loads without asking Hugging Face, which fails behind
    a network that rewrites certificates (seen on the Mac, 2026-12-02)."""
    try:
        from pathlib import Path
        from huggingface_hub import constants
        snaps = Path(constants.HF_HUB_CACHE) / f"models--Systran--faster-whisper-{model_name}" / "snapshots"
        return any(snaps.glob("*/model.bin"))
    except Exception:
        return False


def transcribe_file(path, cache_dir, model_name):
    st = os.stat(path)
    key = hashlib.sha1(f"{os.path.basename(path)}|{st.st_size}|{int(st.st_mtime)}|{model_name}".encode()).hexdigest()[:16]
    sidecar = os.path.splitext(path)[0] + ".words.json"
    if os.path.exists(sidecar):
        # Placeholder media generated without speech (sine fallback) ships its own word timings.
        # Use them directly: whisper can hallucinate words from a sine tone.
        print(f"  using placeholder word timings for {os.path.basename(path)}", flush=True)
        with open(sidecar) as f:
            words = [w for w in json.load(f)["words"] if w["word"]]
        _fill_missing_times(words)
        return words

    cache = os.path.join(cache_dir, f"{os.path.basename(path)}.{key}.json")
    if os.path.exists(cache):
        with open(cache) as f:
            return json.load(f)

    words = []
    wx = _whisperx()
    if wx is not None:
        global _model, _align
        device = "cpu"
        if _model is None:
            print(f"  loading whisperx model {model_name} …", flush=True)
            _model = wx.load_model(model_name, device, compute_type="int8", language="en",
                                   asr_options={"initial_prompt": FILLER_PROMPT}, local_files_only=_cached(model_name))
        print(f"  transcribing {os.path.basename(path)} …", flush=True)
        audio = wx.load_audio(path)
        res = _model.transcribe(audio, batch_size=8, language="en")
        if res.get("segments"):
            if _align is None:
                _align = wx.load_align_model(language_code="en", device=device)
            res = wx.align(res["segments"], _align[0], _align[1], audio, device, return_char_alignments=False)
            for w in res.get("word_segments", []):
                words.append({"word": w.get("word", "").strip(), "start": w.get("start"), "end": w.get("end")})
    if wx is None and not words:
        sys.exit("whisperx is not installed in this Python. Run ./setup.sh (creates .venv with requirements.txt).")

    words = [w for w in words if w["word"]]
    _fill_missing_times(words)
    os.makedirs(cache_dir, exist_ok=True)
    with open(cache, "w") as f:
        json.dump(words, f)
    return words


def _fill_missing_times(words):
    """whisperx leaves some tokens (e.g. digits) unaligned: borrow neighbouring timestamps."""
    for i, w in enumerate(words):
        if w.get("start") is None:
            prev_end = next((words[j]["end"] for j in range(i - 1, -1, -1) if words[j].get("end") is not None), 0.0)
            w["start"] = prev_end
        if w.get("end") is None:
            nxt = next((words[j]["start"] for j in range(i + 1, len(words)) if words[j].get("start") is not None), w["start"] + 0.3)
            w["end"] = max(w["start"] + 0.05, nxt)


def desmear(words):
    """Alignment often stretches the last word before a silence over the whole pause: cap it."""
    for w in words:
        limit = w["start"] + 0.25 + 0.075 * len(w["word"])
        if w["end"] > limit:
            w["end"] = round(limit, 3)
    return words


# ---------------------------------------------------------------- matching
def best_window(target, words):
    """Return (score, i0, i1): the window of `words` (inclusive indices) best matching the target tokens.
    If the line was read more than once (VO: 2 takes each), the LAST near-best reading wins."""
    content = [i for i, w in enumerate(words) if norm(w["word"]) and norm(w["word"]) not in FILLERS]
    n = len(target)
    sm = difflib.SequenceMatcher(autojunk=False)
    sm.set_seq2(target)
    scored = []  # (ratio, a, b) over content indices
    for a in range(len(content)):
        best_here = None
        for L in range(max(1, n - 4), n + 5):
            b = a + L
            if b > len(content):
                break
            sm.set_seq1(canon([words[i]["word"] for i in content[a:b]]))
            r = sm.ratio()
            if best_here is None or r > best_here[0]:
                best_here = (r, a, b)
        if best_here:
            scored.append(best_here)
    if not scored:
        return (0.0, None, None)
    top = max(r for r, _, _ in scored)
    near = [x for x in scored if x[0] >= top - 0.03]
    # Cluster near-best windows that overlap (same reading); keep each cluster's best, take the last cluster.
    clusters = []
    for x in sorted(near, key=lambda x: x[1]):
        if clusters and x[1] < clusters[-1][-1][2]:
            clusters[-1].append(x)
        else:
            clusters.append([x])
    r, a, b = max(clusters[-1], key=lambda x: (x[0], -x[1]))
    return (r, content[a], content[b - 1])


def keep_segments(words, i0, i1, drop=frozenset(), max_pause=MAX_PAUSE, keep_pause=KEEP_PAUSE):
    """Spans (source seconds) covering words[i0..i1] with fillers, struck words (indices in `drop`)
    and long pauses removed (a pause over `max_pause` is shortened to `keep_pause`; reel.json "pauses")."""
    prev_end = words[i0 - 1]["end"] if i0 > 0 else 0.0
    next_start = words[i1 + 1]["start"] if i1 + 1 < len(words) else None
    start = max(prev_end + 0.02, words[i0]["start"] - PAD_IN) if i0 > 0 else max(0.0, words[i0]["start"] - PAD_IN)
    end = words[i1]["end"] + PAD_OUT
    if next_start is not None:
        end = min(end, next_start - 0.02)
    segs, cur_s, last_end = [], start, None
    kept = []
    for i in range(i0, i1 + 1):
        w = words[i]
        if norm(w["word"]) in FILLERS or i in drop:
            if last_end is not None and cur_s is not None:   # several struck words in a row: one cut, not one each
                segs.append([cur_s, last_end + CUT_PAD])
            cur_s = None                                     # a struck first word is cut too (the line starts after it)
            continue
        if cur_s is None:
            cur_s = w["start"] - CUT_PAD
        elif last_end is not None and w["start"] - last_end > max_pause:
            segs.append([cur_s, last_end + keep_pause / 2])
            cur_s = w["start"] - keep_pause / 2
        kept.append(w)
        last_end = w["end"]
    if cur_s is not None:
        segs.append([cur_s, max(end, last_end or end)])
    # Clean up: strictly increasing, non-overlapping.
    out = []
    for s, e in segs:
        if out and s <= out[-1][1]:
            out[-1][1] = max(out[-1][1], e)
        elif e - s > 0.02:
            out.append([round(s, 3), round(e, 3)])
    return out, kept


def retime(t, segs):
    acc = 0.0
    for s, e in segs:
        if t < s:
            return acc
        if t <= e:
            return acc + (t - s)
        acc += e - s
    return acc


STRUCK = re.compile(r"^~~(.+)~~([.,!?;:]*)$")


def struck_words(script, words, i0, i1):
    """Indices of words[i0..i1] said for a ~~struck~~ token of the script (the take is matched with it, the cut drops it)."""
    stoks = script.split()
    flags = [bool(STRUCK.match(t)) for t in stoks]
    if not any(flags):
        return frozenset()
    a = [norm(t.replace("~", "")) for t in stoks]
    idx = [i for i in range(i0, i1 + 1) if norm(words[i]["word"]) not in FILLERS]
    b = [norm(words[i]["word"]) for i in idx]
    drop = set()
    for tag, a1, a2, b1, b2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if tag in ("equal", "replace") and (a2 - a1) == (b2 - b1):
            drop |= {idx[b1 + k] for k in range(a2 - a1) if flags[a1 + k]}
    missing = sum(flags) - len(drop)
    if missing:
        raise ValueError(f"{missing} struck word(s) not found in the reading")
    return frozenset(drop)


def unstrike(script):
    """The script as it will be heard: struck tokens removed (trailing punctuation kept on the previous word)."""
    out = []
    for t in script.split():
        m = STRUCK.match(t)
        if not m:
            out.append(t)
        elif m.group(2) and out:
            out[-1] = out[-1].rstrip(".,!?;:") + m.group(2)
    return " ".join(out)


def display_tokens(script, kept):
    """Use the script's spelling/punctuation where it lines up with what was said."""
    stoks = script.split()
    a = [norm(t) for t in stoks]
    b = [norm(w["word"]) for w in kept]
    out = [w["word"] for w in kept]
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if tag in ("equal", "replace") and (i2 - i1) == (j2 - j1):
            for k in range(i2 - i1):
                out[j1 + k] = stoks[i1 + k]
        elif tag == "replace" and (i2 - i1) > (j2 - j1) > 0:
            # More script words than heard ones ("I lent," heard as "island,"): the script's words, shared out over
            # the heard words in order, so captions show what was said, not the mishearing.
            n, m = i2 - i1, j2 - j1
            for k in range(m):
                out[j1 + k] = " ".join(stoks[i1 + k * n // m:i1 + (k + 1) * n // m])
    return out


def main():
    jobs_path = sys.argv[1]
    with open(jobs_path) as f:
        jobs = json.load(f)
    cache_dir = jobs["cache"]
    model = jobs.get("model") or "small.en"
    pauses = jobs.get("pauses") or {}
    max_pause, keep_pause = float(pauses.get("max", MAX_PAUSE)), float(pauses.get("keep", KEEP_PAUSE))
    transcripts = {}
    for line in jobs["lines"]:
        for p in line["files"]:
            if p not in transcripts:
                transcripts[p] = desmear(transcribe_file(p, cache_dir, model))

    out, problems = {"model": model, "lines": {}}, []
    for line in jobs["lines"]:
        target = canon(line["text"].split())
        cands = []
        for fi, p in enumerate(line["files"]):
            words = transcripts[p]
            score, i0, i1 = best_window(target, words)
            if i0 is None:
                continue
            fillers = sum(1 for w in words[i0:i1 + 1] if norm(w["word"]) in FILLERS)
            cands.append({"file": p, "score": score, "i0": i0, "i1": i1, "fillers": fillers, "order": fi, "n": len(words)})
        if not cands:
            problems.append(f'{line["key"]}: no speech found in {len(line["files"])} file(s) for "{line["text"]}"')
            continue
        # Best match; ties (±0.03) → fewer fillers → later take.
        top = max(c["score"] for c in cands)
        pool = [c for c in cands if c["score"] >= top - 0.03]
        pool.sort(key=lambda c: (c["fillers"], -c["order"], -c["i0"]))
        c = pool[0]
        if c["score"] < 0.5:
            problems.append(f'{line["key"]}: best match only {c["score"]:.2f} for "{line["text"]}" in {os.path.basename(c["file"])}')
            continue
        words = transcripts[c["file"]]
        try:
            drop = struck_words(line["text"], words, c["i0"], c["i1"])
        except ValueError as e:
            problems.append(f'{line["key"]}: {e} ("{line["text"]}" in {os.path.basename(c["file"])})')
            continue
        segs, kept = keep_segments(words, c["i0"], c["i1"], drop, max_pause, keep_pause)
        dur = round(sum(e - s for s, e in segs), 3)
        heard = unstrike(line["text"])
        texts = display_tokens(heard, kept)
        out["lines"][line["key"]] = {
            "kind": line["kind"], "text": heard, "struck": len(drop), "file": c["file"], "score": round(c["score"], 3),
            "takes_considered": len(cands), "fillers_removed": c["fillers"],
            "segments": segs, "duration": dur,
            "words": [{"text": texts[k], "said": w["word"], "start": round(retime(w["start"], segs), 3), "end": round(retime(w["end"], segs), 3)}
                      for k, w in enumerate(kept)],
        }
        print(f'  {line["key"]:>7}  {os.path.basename(c["file"])}  match {c["score"]:.2f}  {dur:.2f}s  fillers cut {c["fillers"]}'
              + (f'  struck {len(drop)}' if drop else ''), flush=True)

    if problems:
        sys.exit("Transcript matching failed:\n  • " + "\n  • ".join(problems))
    with open(jobs["out"], "w") as f:
        json.dump(out, f, indent=1)


if __name__ == "__main__":
    main()
