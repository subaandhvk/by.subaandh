# by.subaandh: read first

## What this repo is
The editing engine for @by.subaandh, a new Instagram page (lifestyle, fitness, random thoughts), cross-posted to
YouTube Shorts and TikTok. One editing style, `viral-short`: Ali Abdaal-inspired talking-head reels, 9:16, 25–45 s.
The engine was copied from `ft.subaandh` (the finance account's repo) on 17 Dec 2026 and given its own style, brand
and bucket. Full brief: `PROJECT.md`. Commands: `README.md`. State of the code: `ENGINE.md`.

## Media: `gs://by_subaandh`
Every reel's takes, b-roll and renders live in the bucket `by_subaandh`, under `reels/<id>/` (`takes/`, `vo/`,
`broll/`, `renders/`). Config: `live/cloud.json`. `npm run build` pulls what is missing; `npm run assets -- push <id>`
uploads. Never put media in git.

## The style (every reel is this one)
| | |
|---|---|
| style | `viral-short` (`styles/viral-short.json`) |
| skill (the workflow) | `viral-short` (`template/skills/viral-short/SKILL.md`, installed into `.claude/skills/`) |
| spec | `reels/<id>/reel.json` (`"style": "viral-short"`, `"category": "lifestyle" \| "fitness" \| "thoughts"`) + `SCRIPT.md` |
| example | `reels/by-00-example/reel.json` (shape only, not a post) |
| measured from | `styles/reference/ali-talking-head.md` (three Ali Abdaal reels: structure and rhythm only, nothing copied) |

Face ~90 % of the time, hook headline on frame 0 built word by word, boxed captions with the current word lit,
punch-ins (1.0 / 1.15 / 1.3) at sentence starts, pauses cut to 0.15 s, one ask at the end, the end card looping back.

## Rules
- Use the `viral-short` skill for any editing work. Don't invent a second look or a one-off variant: a change to the
  style goes into `styles/viral-short.json` and the skill, applies to every later reel, and needs my OK first.
- The spec is the contract: edit `reel.json` / `SCRIPT.md` / `graphics.json`, never the generated `build/` files;
  cut takes only with the skill's scripts.
- Lines are my words: cut with `~~word~~`, never reword a recorded line.
- Never invent a fact or number about me (weights, body stats, places, routines, money). Ask.
- Private unless I approve for that post: salary, net worth, savings, investing amounts, where I live or train.
- One accent-coloured focus per screen and at most one Lora italic word.
- Nothing is pushed to the bucket, posted, or created in Google Cloud without my OK, each time.
- Money stories belong on @ft.subaandh (the `ft.subaandh` repo), not here.
- When I say "update status: …", edit only `live/status.md`.
- Keep `ENGINE.md` live: update it in the same change when a feature lands, a reel's state changes or a limit is found.
- `PROJECT.md` items marked **proposed** (pillars, audience, brand) are not decided: ask before treating them as fixed.
