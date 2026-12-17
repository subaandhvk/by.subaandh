# Engine

Last updated: 2026-12-17

The state and direction of the editing engine in this repo (the code, not the account). The account, the style and
the rules: `CLAUDE.md` and `PROJECT.md`. Posts and results: `live/status.md`. Update this file in the same change as
the work.

## Goal

Go from one vertical recording to a finished, on-brand reel for @by.subaandh with as little manual editing as
possible, in **one style**, `viral-short` (Ali Abdaal-inspired talking head, 9:16, 25–45 s), with media in
`gs://by_subaandh` and Claude Code driving it through the spec (`reels/<id>/reel.json`).

## Principles

1. **The spec is the contract.** A model or a person writes `reel.json`; only the engine produces video.
2. **One style.** A style is a settings file (`styles/viral-short.json`) plus a workflow skill
   (`template/skills/viral-short/`). Change it in those two places, never per reel by hand.
3. **Validation is the gate.** A spec that breaks a rule fails loudly before anything renders.
4. **Never invent facts or numbers.** Everything on screen comes from the script, the spec or `live/status.md`.
5. **Deterministic.** The same spec and the same media give the same video.

## Where it came from

Copied on 2026-12-17 from `ft.subaandh` (the finance account's engine, working tree of that date, including its
uncommitted changes), short form only:

- **Kept:** the reel pipeline (`template/scripts/`, Node + HyperFrames): `reel.json` → validate → match each line in
  the takes (whisperx) → voice chain → face clips and b-roll → timeline → HyperFrames composition → render, mix,
  −14.5 LUFS. The 7 registered beats (`face_hook`, `text`, `split`, `checklist`, `line_chart`, `cost`, `end_card`),
  media sync (`template/assets/`), the container (`Dockerfile`, `template/docker/`), the take scripts
  (`wide_take.py`, `fade_band.py`), the pinned HyperFrames skills.
- **Kept as a library only:** `template/longform/` (`reel_graphics.py` imports its bundled map outlines;
  `analyze.py` measured the Ali Abdaal references). No long-form workflow, command or skill here.
- **Dropped:** `npm run long`, the `longform-explainer` skill, ft's styles, episodes, reels, live data and docs.
- **Changed:** the style (`viral-short` replaces `short-explainer`), the skill (`viral-short`, from
  `shortform-explainer`), the categories (`lifestyle`, `fitness`, `thoughts` replace `finance`), the brand palette
  (proposed, below), the bucket (`gs://by_subaandh`), the image name (`by-reels:latest`), the pack name
  (`by-reels-template.zip`), the package name (`by-reels`).
- **Unchanged on purpose:** the `FT_*` environment variable names, the GCP project `subaandh-editor` and the engine
  service account `ft-engine` (shared with ft.subaandh), the VM scripts.

## The style: `viral-short`

Built on the measurements in `styles/reference/ali-talking-head.md` (three Ali Abdaal vertical reels, 3 Dec 2026).
It switches on engine features ft's style left off:

| feature | reel key | ft (`short-explainer`) | here |
|---|---|---|---|
| boxed captions, current word lit | `captions` | off | `"box"` |
| punch-ins at changes | `punch` | off | `[1.0, 1.15, 1.3]` |
| face share | `face_share` | 0.5 | 0.9 |
| picture change at least every | `pace` | 3.0 s | 2.0 s |
| pauses inside a line | `pauses` | 0.4 → 0.2 | 0.3 → 0.15 |
| target length | `target_duration_s` | 35 | 40 |

Checked 2026-12-17: `npm test` passes (22 Node tests, 11 asset tests, 9 tracker tests); `reels/by-00-example`
validates with `"style": "viral-short"` (`npm run checklist` writes its RECORD.md with the `thoughts` setup).
**Not yet built or rendered end to end:** no recording exists yet.

## Brand (proposed, waiting for the owner's OK)

`template/brand.css`: warm charcoal `#171513` background, off-white `#FAF6F0` text, tangerine `#FF8A4C` as the one
focus (7.7:1 on charcoal), warm stone `#BDB4A8` labels, `#36312B` tracks. Applied by swapping ft's colours one for
one in `brand.css`, the components' `animate.js` files that hard-code colours (checklist, line_chart, and the
dormant list, places, route, sheet, bar_allocation, workout), `reel_graphics.py` and `fade_band.py`.

## Reels in the repo

| reel | state |
|---|---|
| `by-00-example` | example spec only (the shape of a viral-short reel); no takes, never posted |
| `reel-1-17-floors` | silent cut rendered 17 Dec 2026 (28.0 s, text over the commute footage, voiceover and home face hook to come); script in `SCRIPT.md`. The 12 clips are in `takes/` in the bucket; the reel uses them as b-roll (hard links in `broll/` locally, not pushed) |

## Next

In order. The choices in brackets are proposals, not decisions.

1. ~~Cloud access~~: done 2026-12-17 (owner's OK): `ft-engine@subaandh-editor` has `roles/storage.objectAdmin` on
   `gs://by_subaandh` (bucket in US, created by the owner, not by setup.sh); the engine account lists it.
2. First real reel end to end (`reel-1-17-floors`): record, build, render, compare against the references (face share, punch rhythm,
   caption legibility, words per minute after pause cuts).
3. Brand sign-off; then calibrate `fade_band.py`'s default colour so it lands on `#171513` after the grade.
4. Caption box in the style's look: the references use a light box with dark words; ours is a charcoal box (84 %)
   with off-white words. [Try a light box variant only if the first renders read poorly on bright backgrounds.]
5. Engine gaps the references show (from `styles/reference/ali-talking-head.md`): a photo card above the head (b-roll
   is full screen today), a fourth punch level (1.5), a CTA pill on the end card.
6. Separate the VM from ft's (`template/cloud/vm/` still names `ft-reels:latest` and ft's VM), if a VM is wanted here.

## Known limits

- Inherited from ft (checked there): reels are 9:16 at 30 fps only; English only; transcription on CPU with
  `small.en` (use `REEL_WHISPER_MODEL=large-v3` when a line is misheard); one render at a time on the Mac; only
  transcripts are cached, media is re-encoded on every build; no music track (added in each app); b-roll must be
  video (turn a photo into a 12 s mp4 first).
- `"captions": "box"` turns keyword cards off (`timeline.mjs`).
- `punch` allows 2–4 levels from 1.0 to 1.6; the build warns above 8 hard cuts between beats (`MAX_HARD_CUTS`), which
  does not count punch-ins.
- `fade_band.py`'s default colour is not calibrated for the new background (ft's emerald needed a pre-shifted value).
- Dormant code inherited from ft (unregistered beats `list`, `places`, `route`, `sheet`, `bar_allocation`,
  `workout`, …; the tracker in `template/tracker/`; pie and orbit marks): candidates for removal once the style settles.
- The tracker (`npm run numbers`) has no `live/tracker.json` here; a reel with `[[metric]]` tokens fails to build.
- The VM scripts (`template/cloud/vm/`, `npm run vm`) are ft's, unchanged.
- B-roll clips have no rotate option: a clip filmed rotated against its metadata (reel-1-17-floors `101946`, upside
  down; `102031`, sideways) needs an upright copy made with ffmpeg first (found 2026-12-17).
- Setup on this Mac's network: pip needs the system certificates (`REQUESTS_CA_BUNDLE` / `PIP_CERT`, README →
  Troubleshooting); with them `./setup.sh` completed on 2026-12-17.
- Native setup is Mac only (`setup.sh` uses Homebrew); elsewhere use the container.
