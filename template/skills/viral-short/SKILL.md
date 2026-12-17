---
name: viral-short
description: The owner's short-form reel style for @by.subaandh ("viral-short", an Ali Abdaal-style talking head: face on screen almost all the time, hook text on frame 0, boxed word-by-word captions, punch-ins at sentence starts, tight pauses, overlays over the face). Use when making a 9:16 reel for Instagram (cross-posted to YouTube Shorts and TikTok) about lifestyle, fitness or a random thought: picking the idea, writing the hook and script, cutting the takes, reels/<id>/reel.json, build, checks, render, and the posting package (caption, hashtags, Shorts title, pinned comment). Not for @ft.subaandh finance reels (that is the ft.subaandh repo).
---

# Viral short (the by.subaandh style)

A 25–45 s talking-head reel that makes **one** point with energy and earns **one** action (a comment or a save). The
face is the picture; words and graphics go over it. The engine is `npm run build | render` (README → Commands). The
rules in `CLAUDE.md` still apply: nothing is pushed or posted without the owner's OK, never invent a fact or number,
private figures stay private.

Scripts (run from the repo root): `.claude/skills/viral-short/scripts/wide_take.py` and `fade_band.py` (source in
`template/skills/viral-short/`, installed by `npm run skills -- install viral-short`).

## What "Ali Abdaal style" means here (measured, not guessed)

Three of his vertical reels were measured on 3 Dec 2026 (`styles/reference/ali-talking-head.md`; videos in the
bucket only, never in the repo). Structure, rhythm and layout are taken from them; footage, words, music, graphics
and colours are not.

| | references | `viral-short` |
|---|---|---|
| face on screen | 93–100 % (one at 61 %) | `face_share` 0.9 |
| face sizes | 1.0 / 1.15 / 1.3 / 1.5, changed at sentence starts | `punch` [1.0, 1.15, 1.3] |
| a framing is held at least | 1.0–2.0 s | `pace` 2.0 |
| pauses (9 in 10 shorter than) | 0.16–0.28 s | `pauses` 0.3 → 0.15 |
| words per minute | 222–280 | from cutting pauses, never from asking the owner to talk faster |
| captions | every line, small box on the chest, the current word lit | `captions` "box" |
| hook | text on frame 0 above the head, built word by word, one word or number set apart | `face_hook` + `reveal_s` + `hook_gold_word` |
| ending | a spoken ask with one word to comment, in a pill | `split` question → `end_card` with the word |

Three zones on every frame: **top third** (about 10–33 %): headline, list card; **middle** (35–60 %): the face,
kept clear; **chest** (60–78 %): captions. Nothing in the top 220 px or the bottom 380 px (platform UI).

## 1. Pick the idea

One idea per reel. If it needs "and also", it is two reels. Pillars (PROJECT.md): **fitness** (training on a full-time
job, progress, routines), **lifestyle** (Paris life as an Indian expat, routines, small systems), **random thoughts**
(an opinion, a realisation, a lesson). Set `"category"` in `reel.json` to `fitness`, `lifestyle` or `thoughts`.

Strong shapes, best first:
1. **Experiment:** "I did X for 30 days" → what was hard → what changed (a list) → would you?
2. **Contrarian thought:** a common belief → why I stopped believing it → what I do instead.
3. **Specific system:** "my 3-part morning / gym / Sunday routine", each part on its word.
4. **Story with a turn:** the moment → the mistake → the lesson, the turn said out loud.

## 2. Hook and script (`reels/<id>/SCRIPT.md`)

Write it before touching media.

| part | time | rule |
|---|---|---|
| **Hook** | 0–3 s | face on frame 0 with the headline above the head (`face_hook` `first_frame_text`), built word by word (`reveal_s` 0.8–1.5). About 5 words, simple English, understood muted in 1 s, **different from the spoken line**. One word or number in the accent colour (`hook_gold_word`). The first spoken line starts at once: no "Hi, I'm", no intro, no logo |
| **Stakes** | 3–8 s | why it matters or what went wrong, said as yours, with a short headline at the top in different words (`text`, `"face": "under"`, `"build": true`, `"position": "top"`, `"shade": "top"`) |
| **Payoff** | 8–35 s | the list, the system or the lesson: `checklist` with `"card": true` over the face, each item on its spoken word; or one `text` headline per sentence |
| **Turn** | optional | a line that reframes the payoff ("But the real change wasn't sleep."): a `text` headline or a `strike` mark |
| **Ask** | last line | one ask: **comment** one word ("Comment 10 if you're in") or **save** (for a routine). Never both, never "follow for more". `split` with the question, then `end_card` with the word |

Delivery: energetic and warm, smile before the first word, talk to one friend. The owner's teleprompter at 130–140 WPM
already feels fast: keep scripts short (a 35 s reel is about 75–85 words) and let the engine cut the pauses.

SCRIPT.md holds: title, pillar, the first frame, the line table (beat · line as said · on screen), the takes table,
the posting package (§ 7) and a "Built" log. Lines are the owner's words: cut with `~~word~~` in a `vo_line`, never
reword them after recording.

## 3. Takes (`reels/<id>/takes/`)

Record vertical, front camera, the whole script on camera, 3–4 readings (`npm run checklist -- <id>` writes
`RECORD.md` with the setup for the category). Any file whose name starts with the take name counts (`self.mov`,
`self_2.mov`); the build picks the best reading of each line.

Framing: face centre at 43–50 % from the top, so the top third is free for text. If a take sits too high or too
low, reframe it with the scripts (pixels as displayed):

```bash
.venv/bin/python -I .claude/skills/viral-short/scripts/wide_take.py <src> <in_s> <out_s> <face cx,cy,h> <face_px> <face_y> /tmp/take.mp4
.venv/bin/python -I .claude/skills/viral-short/scripts/fade_band.py /tmp/take.mp4 <band top> <band bottom> reels/<id>/takes/self_1.mp4
```

Start each clip in the pause before its line and end it after the last word. Record source, in → out and band in the
takes table. B-roll (back camera: the gym set, the street, the desk) goes in `broll/`.

## 4. reel.json

```jsonc
{
  "id": "by-01-no-phone", "title": "No phone before 10 am",
  "style": "viral-short",            // face 90 %, boxed captions, punch 1.0/1.15/1.3, pauses 0.3 → 0.15, pace 2 s, sfx, loop end
  "category": "thoughts",            // lifestyle | fitness | thoughts
  "face_take": "self",
  "beats": [ … ]
}
```

The model is `reels/by-00-example/reel.json` (an example, not a post). The style (`styles/viral-short.json`) holds
every reel-level setting; write one in `reel.json` only to change it for this reel.

| beat | use it for |
|---|---|
| `face_hook` | the opener, always: `first_frame_text`, `hook_gold_word`, `reveal_s`; `marks` for a tile or a strike on a word |
| `text` | one headline over the face (`"face": "under"`, `"build": true`, `"position": "top"`, `"shade": "top"`), or over b-roll |
| `checklist` | a list said aloud: `"card": true` + `"face": "under"`, each item on its `sync_word`, `"ok": true` (✓) or `false` (✗), the newest in the accent colour; `"shown"` + `"fix_word"` turns every ✗ into a ✓ |
| `split` | the closing question: headline in the top half, face in the bottom half |
| `end_card` | always last: the comment word or "Save this", `gold_word` on it, `"duration_s": 2` |
| `cost`, `line_chart` | only when a real amount or a real tracked line is the point (a spend, a lift going up from a real log). A € / $ / £ on screen makes it a money reel: the end card then needs "My own record, not advice." |

On any face beat: `"zoom": [{"word", "to", "over_s"}]` for a deliberate push on one key word (1.2 at most), on top of
the style's punch-ins; `"sfx": [{"word", "sound"}]` from the calm set (`hit`, `swell`, `unlock`, `tick`), one
swell → unlock per reel at most.

## 5. Build, look, render

```bash
npm run build -- <id>            # validate, match lines in the takes, voice, video, timeline
npm run stills -- <id> --moments # one frame per beat and per change of picture
npm run render -- <id>           # → reels/<id>/build/<id>_final.mp4, ≈ −14.5 LUFS
```

Check before showing the owner:
- every line matched (the build prints a score per line; below ~0.9, re-cut the take wider or record again);
- frame 0: the face and the hook headline, no fade, nothing in the top 220 px or the bottom 380 px;
- the face is never covered between 35 and 60 % of the height; captions never sit on the chin;
- punch-ins change at sentence starts, never mid-word; the face never jumps size inside a word;
- one accent-coloured focus and at most one italic word per screen;
- −14.5 LUFS ± 0.5; total under 45 s (aim 30–40 s);
- re-transcribe the final audio when a line seems to end early (whisper can drop words).

Then the owner watches it. With their OK: `npm run assets -- push <id>` (to `gs://by_subaandh/reels/<id>/`).

## 6. A copy without captions

`npm run build -- <id> --no-captions && npm run render -- <id> --suffix _no_caption`, for a platform that adds its
own. Never change `reel.json` for it.

## 7. Posting package (in SCRIPT.md, for the owner to post)

- **Instagram / TikTok caption:** the hook as a line, the point in 2–3 short lines, the one ask. Then 3–5 hashtags:
  one broad (#fitness, #lifestyle), two or three specific (#morningroutine, #gymmotivation, #expatlife), never
  #fyp-style tags.
- **YouTube Shorts:** title = the hook (≤ 60 characters); description = three hashtags; pinned comment = the ask.
- **Stories:** one "New reel" story with a link sticker. Never re-post the reel itself.
- After 48 h, note views, skip rate, average watch time, sends, saves and follows in `live/status.md` when the
  owner says "update status".

## What the engine does for this style (don't redo by hand)

Line matching across takes, filler and pause cutting, `~~word~~` cuts, voice chain and −14.5 LUFS master, studio
skin (classic filters, never AI), punch-ins cycled at changes, boxed captions with the current word lit, word-timed
graphics, the pace of picture changes, ticks on list lines, the end card fading back into frame 0 (`loop_end`), the
small-print check on money reels. Brand: `template/brand.css` (warm charcoal, off-white, one tangerine focus,
Poppins, Lora italic at most once; proposed 17 Dec 2026). No whooshes, shakes, glitches or zoom blur.
