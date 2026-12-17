# by.subaandh: the reel engine

Short-form talking-head reels for @by.subaandh (lifestyle, fitness, random thoughts), in one style, `viral-short`:
Ali Abdaal-inspired, rendered with [HyperFrames](https://hyperframes.heygen.com) and ffmpeg, driven by Claude Code.
Everything on screen comes from a spec (`reels/<id>/reel.json`); only the engine makes video. Media lives in the
Google Cloud Storage bucket **`gs://by_subaandh`**.

| | `viral-short` |
|---|---|
| what | reels for Instagram, cross-posted to YouTube Shorts and TikTok, 25–45 s |
| frame | 9:16, 1080×1920, 30 fps |
| look | the face ~90 % of the time; a ~5-word hook headline on frame 0, built word by word; boxed captions on the chest with the current word lit; punch-ins 1.0 / 1.15 / 1.3 at sentence starts; list cards and headlines over the face; one ask at the end; the end card loops back to frame 0 |
| spec | `reels/<id>/reel.json` + `SCRIPT.md` (+ `graphics.json`) |
| settings | `styles/viral-short.json` |
| workflow (Claude skill) | `viral-short` (`template/skills/viral-short/SKILL.md`) |
| example | `reels/by-00-example/reel.json` |

Brand (`template/brand.css`, proposed): warm charcoal, off-white text, one tangerine focus per screen, Poppins,
at most one Lora italic word, studio skin (classic filters, never AI), no whooshes, shakes or glitches.

## Making a reel with Claude Code

```
you:    "New reel: I stopped using my phone before 10 am for 30 days. Takes are in the bucket under reels/by-01-no-phone/takes."
Claude: viral-short skill → hook options rated → SCRIPT.md + reel.json → build → stills → render → you watch
you:    "ok, push it"  → npm run assets -- push by-01-no-phone
```

By hand:

```bash
mkdir -p reels/by-01-x/takes          # or upload takes to gs://by_subaandh/reels/by-01-x/takes/
#   write reels/by-01-x/SCRIPT.md and reel.json ("style": "viral-short", "category": "thoughts")
npm run checklist -- by-01-x          # RECORD.md: recording setup for the category, numbered script, b-roll list
npm run placeholders -- by-01-x       # optional: test media for anything not recorded yet, to check the layout
npm run build -- by-01-x              # pull media, validate, match lines in the takes, voice, video, timeline
npm run stills -- by-01-x --moments   # one frame per beat and per change of picture
npm run render -- by-01-x             # → reels/by-01-x/build/by-01-x_final.mp4, ≈ −14.5 LUFS
npm run assets -- push by-01-x        # with the owner's OK: takes, b-roll and the render to the bucket
```

## New computer

```bash
git clone git@github.com:subaandhvk/by.subaandh.git && cd by.subaandh
./setup.sh                                # Node 22+, ffmpeg with zscale, python 3.9–3.13; npm ci, .venv, headless Chrome
npm run skills -- install                 # the viral-short skill + the HyperFrames skills, then start a new Claude session
npm run assets -- check                   # bucket access
npm test
```

The first build downloads the whisper and alignment models (about 0.8 GB, cached in `~/.cache`).

## First-time cloud setup (once, with the owner's OK)

The bucket config is `live/cloud.json`: project `subaandh-editor`, bucket `gs://by_subaandh`, and ft.subaandh's
engine key (`~/.config/ft-subaandh/engine-sa.json`, service account `ft-engine@subaandh-editor`). On 17 Dec 2026
that account could not list `gs://by_subaandh` (403: no access, or the bucket doesn't exist yet). Either:

```bash
# A. let the setup script create the bucket if needed and grant the engine account (safe to re-run)
template/cloud/setup.sh subaandh-editor by_subaandh europe-west1

# B. the bucket already exists in another project: grant the engine account on it only
gcloud storage buckets add-iam-policy-binding gs://by_subaandh \
  --member=serviceAccount:ft-engine@subaandh-editor.iam.gserviceaccount.com --role=roles/storage.objectAdmin
```

Run it as the Google account that owns the project (your personal gcloud login, not a work account). Then
`npm run assets -- check`. Environment variables `FT_BUCKET` and `FT_CREDENTIALS` override `live/cloud.json`.

## reel.json

```jsonc
{
  "id": "by-01-no-phone", "title": "No phone before 10 am",
  "style": "viral-short", "category": "thoughts", "face_take": "self",
  "beats": [
    { "type": "face_hook", "take": "self", "vo_line": "For thirty days I didn't touch my phone before ten in the morning.",
      "props": { "first_frame_text": "No phone before 10 am.", "hook_gold_word": "10", "reveal_s": 1.2 } },
    { "type": "text", "face": "under", "vo_line": "The first week was honestly awful. I kept reaching for it.",
      "props": { "text": "Week 1 was awful.", "build": true, "position": "top", "shade": "top" } },
    { "type": "checklist", "face": "under", "vo_line": "Then three things changed. I slept better, I trained earlier, and I actually finished books.",
      "props": { "card": true, "title": "What changed", "items": [
        { "text": "Better sleep", "sync_word": "slept", "ok": true },
        { "text": "Earlier workouts", "sync_word": "trained", "ok": true },
        { "text": "Finished books", "sync_word": "finished", "ok": true } ] } },
    { "type": "split", "take": "self", "vo_line": "Could you do one week? Comment ten if you're in.",
      "props": { "text": "Could you do one week?", "gold_word": "one" } },
    { "type": "end_card", "props": { "text": "Comment 10", "gold_word": "10" } }
  ]
}
```

What the style sets (write a key in `reel.json` only to change it for that reel):

| key | viral-short | meaning |
|---|---|---|
| `category` | lifestyle | `lifestyle`, `fitness` or `thoughts`: the recording setup in `RECORD.md` (`template/categories.json`) |
| `face_led` | true | every line is read on camera (in `takes/`); the build finds each line's best reading |
| `face_share` | 0.9 | the face about 90 % of the time |
| `pace` | 2.0 | a change of picture at least every ~2 s |
| `captions` | "box" | captions on every line in a small box on the chest, the word being said lit (turns keyword cards off) |
| `punch` | [1.0, 1.15, 1.3] | face sizes cycled at each change on face shots |
| `pauses` | 0.3 → 0.15 | inside a line, pauses over 0.3 s are cut to 0.15 s |
| `skin` | studio | skin-masked smoothing, glow, grain (classic filters) |
| `target_duration_s` | 40 | the build warns when the reel runs more than 3 s over |
| `ticks`, `sfx`, `loop_end` | true | a tick as list lines land; the calm sound set; the end card fades back into frame 0 |

Other reel-level keys: `"face_take"` (match lines only in that take), `"money": false|true` (override the money-reel
check), `"voice_only": true` (no face at all; rare in this style).

### The beats

| beat | shows | in this style |
|---|---|---|
| `face_hook` | the face full screen, `first_frame_text` on frame 0, built over `reveal_s`, `hook_gold_word` in the accent | the opener, always |
| `text` | one headline over the face (`"face": "under"`) or b-roll; `build` brings it in word by word | the stakes, a turn, one line per sentence |
| `checklist` | ✓ / ✗ lines, each on its spoken word; `"card": true` = a card in the top third over the face | lists, routines, "what changed" |
| `split` | a headline in the top half, the face in the bottom half | the closing question |
| `end_card` | the closing card (2 s) | the comment word or "Save this" |
| `cost`, `line_chart` | an amount over b-roll; a line from a CSV | only when a real amount or tracked line is the point |

Each `template/components/<type>/schema.json` documents every prop. Beat-level keys: `"face"` (`false`, `true`,
`"under"`), `~~word~~` cuts in a `vo_line`, `sync_word`, `"zoom"` (a push on one word), `"sfx"`, `"broll"` (clips with
`in`/`out`/`x`/`y`/`zoom`/`grade`), `marks` on `face_hook` and `text` (an icon `tile`, a face `track`, a `strike`).

Slides for b-roll: `reels/<id>/graphics.json` → `npm run graphics -- <id>` → `broll/<name>.mp4`.

## Media in Google Cloud Storage

```
gs://by_subaandh/reels/<id>/takes/    face takes        ⇄ reels/<id>/takes/
                            vo/       voice-over        ⇄ reels/<id>/vo/
                            broll/    b-roll            ⇄ reels/<id>/broll/
                            renders/  <id>_final.mp4    ← reels/<id>/build/<id>_final.mp4 (push only)
```

| command | does |
|---|---|
| `npm run assets -- check` | config, credentials and bucket access |
| `npm run assets -- ls [<id>]` | reels in the bucket, or one reel's files |
| `npm run assets -- status <id>` | per file: in sync, local only, bucket only, or different |
| `npm run assets -- pull <id>` | download what this machine is missing |
| `npm run assets -- push <id>` | upload new media and the latest render (owner's OK first) |
| `npm run assets -- link <id> [<file>] [--hours N]` | a private link to the render to watch on a phone (12 h default) |

`build` pulls a reel's missing media first; `--offline` skips the bucket. Nothing is deleted and nothing is silently
replaced: a file that differs on the two sides is reported and left alone (`--force` to choose a side).

## Scripts

| command | does |
|---|---|
| `npm run checklist -- <id>` | `RECORD.md`: recording setup, numbered script, b-roll table |
| `npm run placeholders -- <id>` | test media for anything missing |
| `npm run build -- <id>` | whisperx → transcript, line matching, voice chain, video processing, `timeline.json`, `index.html` |
| `npm run render -- <id>` | HyperFrames render, voice mix, master to ≈ −14.5 LUFS → `build/<id>_final.mp4` |
| `npm run all -- <id>` | build + render (`--quality draft` for fast previews) |
| `npm run stills -- <id> [--moments]` | PNG frames → `build/stills/` |
| `npm run preview -- <id>` | HyperFrames Studio for a built reel on port 3002 |
| `npm run graphics -- <id>` | a reel's `graphics.json` → vertical slides in `broll/` |
| `npm run assets -- …` | media in the bucket (above) |
| `npm run image [-- run …]` | the engine as a container (`by-reels:latest`) |
| `npm run skills -- check\|install\|remove` | the Claude Code skills pinned in `template/skills/skills.json` |
| `npm test` | unit tests (pacing, timeline, assets, tracker) |

### Claude Code skills

`npm run skills -- install` installs into `.claude/skills/` (gitignored): `viral-short` (this repo's style, source in
`template/skills/viral-short/`) and `hyperframes`, `hyperframes-cli`, `hyperframes-registry` (the renderer's rules,
CLI and ~450 ready-made blocks, pinned to the HyperFrames version in `package.json`). After editing the style skill,
`npm run skills -- install viral-short` copies it again.

## What build does

1. **Transcript:** whisperx (`small.en`; `REEL_WHISPER_MODEL=large-v3` when a line is misheard) transcribes every
   take with word timestamps (cached). Each line is matched against every reading; the best match wins. Fillers are
   cut and pauses shortened (`pauses`).
2. **Voice:** highpass → denoise → EQ → compressor → loudnorm −15 LUFS → short fades.
3. **Video:** HDR detected and tone-mapped to SDR, 9:16 crop, warm grade, light sharpening, the reel's `skin`;
   face clips made larger so punch-ins stay sharp.
4. **Timeline:** `build/timeline.json` from the real audio lengths, with the punch-in plan and caption words.
   Warns when the reel runs more than 3 s over `target_duration_s`.

## Folder layout

```
CLAUDE.md, AGENTS.md         the rules for Claude and other agents (read first)
PROJECT.md                   the account: who, pillars, style, brand, script rules, boundaries
ENGINE.md                    the code: what works, next steps, known limits
live/status.md               posts, approved figures, next up, results
live/cloud.json              the bucket (gs://by_subaandh) and the key used to reach it
styles/viral-short.json      the style's reel-level defaults
styles/reference/            the Ali Abdaal measurements the style is built on (no media)
reels/<id>/                  reel.json, SCRIPT.md, graphics.json, data/ (takes/, vo/, broll/, build/ not in git)
template/
  skills/                    the viral-short skill (+ scripts) and skills.json (pins)
  components/<type>/         the beats: index.html, animate.js, schema.json; components/index.js = registry
  scripts/                   build, render, stills, preview, checklist, placeholders, transcribe.py, reel_graphics.py, lib/
  runtime/                   in-browser runtime: reelkit.js, marks.js, icons.js
  brand.css, fonts/, vendor/ colour + type tokens, Poppins and Lora (bundled), GSAP
  categories.json            lifestyle / fitness / thoughts: recording setup and the money rule
  assets/                    media in Cloud Storage (Python): store.py, sync.py, cli.py, tests
  longform/                  kept as a library only (map outlines for reel_graphics.py, reference analysis); no long-form workflow here
  tracker/                   tracker numbers (dormant here; inherited from ft.subaandh)
  cloud/, docker/            Google Cloud setup, the editing VM (not adapted yet), the container entry point
Dockerfile, .dockerignore    the engine image
```

## Troubleshooting

- **`pip install` or the first build fails with `CERTIFICATE_VERIFY_FAILED`** (a network that intercepts TLS): export
  the CA bundle (`security find-certificate -a -p /Library/Keychains/System.keychain /System/Library/Keychains/SystemRootCertificates.keychain > ~/ca.pem`),
  then `export REQUESTS_CA_BUNDLE=~/ca.pem SSL_CERT_FILE=~/ca.pem` and re-run.
- **`access denied (403)` from `npm run assets`**: the engine account has no role on `gs://by_subaandh` yet (First-time cloud setup).
- **`sync_word … not heard`**: the transcript spelled it differently; pick a nearby word or check `build/transcript.json`.
- **`best match only 0.4x`**: that line isn't in the takes, or the take is in the wrong folder.
- **Two renders at once fail with "ffprobe deadline"**: run reels one after the other.
