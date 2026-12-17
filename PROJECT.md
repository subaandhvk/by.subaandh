# Project: @by.subaandh (lifestyle, fitness and random thoughts)

> Stable rules, written 17 Dec 2026 when the account and this repo were started. Posts, figures and results live in
> `live/status.md`; if the two disagree, `live/status.md` wins. Items marked **proposed** wait for the owner's OK.

## In one line
A new Instagram page where Subaandh, an Indian AI engineer living in Paris, shares how he trains, lives and thinks,
in short, high-energy talking-head reels edited in a viral, Ali Abdaal-inspired style by an engine Claude Code drives.

## Who I am
- Subaandh, from Tamil Nadu, India. AI engineer living in Paris, working full time.
- Training is a real part of my week; this page is where it lives, with everyday life and the ideas I keep thinking about.
- Sister account: @ft.subaandh is finance only (its own repo, `ft.subaandh`). Money stories stay there; here money
  appears only as a priced detail inside a life story.

## How to work with me
- Honest creative partner: rate ideas out of 10, rank them, pick a winner, and say plainly when an idea is weak.
- Always show the improved "say this" version instead of only explaining the problem.
- Direct and practical, no generic creator advice. I write short messages: match that, but do the deep work behind the reply.
- Check facts before stating them. One clear question at a time. Silence is not agreement.
- "update status: …" edits `live/status.md` only.

## The account
- Handle: @by.subaandh (new, Dec 2026). English. Cross-posted to YouTube Shorts and TikTok.
- Promise: real routines and honest thoughts from someone with a full-time job, a gym habit and a life abroad.
- Audience (**proposed**): 20–34, people with a full-time job who want to train, live and think a bit better;
  India + Europe; men and women.

## Content pillars (**proposed**)
1. **Fitness:** training around a full-time job, progress over months, what I changed and why, gym routines.
2. **Lifestyle:** Paris life as an Indian expat, routines, small systems that make days better, 30-day experiments.
3. **Random thoughts:** an opinion, a realisation, a lesson I keep coming back to, said in under 40 seconds.
- Every reel makes **one** point a viewer can use or argue with. If it is only "look at my day", it needs a point.

## Editing style: `viral-short` (Ali Abdaal-inspired)
The one look for every reel on this page. Measured from three Ali Abdaal vertical reels (`styles/reference/`):
structure, rhythm and layout only; no footage, words, music, graphics or colours are copied.
- **Face is the picture:** on screen about 90 % of the time; headlines and lists go over it, never instead of it.
- **Hook on frame 0:** a ~5-word headline above the head, built word by word, one word or number in the accent colour;
  it is not the first spoken line. No intro, no "Hi, I'm", no logo.
- **Captions on every line** in a small box on the chest, the word being said lit.
- **Punch-ins, not cutaways:** three face sizes (1.0, 1.15, 1.3) changed at sentence starts; the picture changes about
  every 2 s.
- **Tight speech:** pauses cut to about 0.15 s by the engine. I never speak faster for it.
- **One ask at the end:** comment one word, or save. The end card loops back into the first frame.
- **Sound:** a soft hit on frame 0, ticks as list lines land, at most one swell → unlock reveal. No whooshes,
  glitches, shakes or zoom blur. Music is added in each app.
- Settings: `styles/viral-short.json`. Workflow: the `viral-short` skill (`template/skills/viral-short/SKILL.md`).

## Script rules
- Open loop: the hook creates a question the payoff answers late; the ending invites a comment.
- On-screen headline is different from the spoken words, understood muted in 1 s, simple English, about 5 words.
- Spoken lines sound like talking to one friend. Lead with the relatable problem, then the proof.
- 25–45 s, aim 30–40 s: about 75–85 words for 35 s. Verify word count before stating a runtime.
- For each reel give: the hook headline, a paste-ready teleprompter block, the on-screen headline sequence, delivery
  marks, shot flow (front camera for talking, back camera for b-roll), caption, pinned comment.

## Brand (**proposed** 17 Dec 2026, in `template/brand.css`)
Warm, energetic, personal; deliberately different from @ft's emerald and gold.
- Warm charcoal `#171513`, ~60 %: backgrounds, shades, caption box.
- Off-white `#FAF6F0`, ~30 %: headlines and text.
- Tangerine `#FF8A4C`, ~10 %: the **one** focus per screen (a number, one keyword, the comment word). 7.7:1 on charcoal.
- Warm stone `#BDB4A8`: labels and small print. Dividers `#36312B`.
- Poppins for headlines and numbers; Lora italic at most one word per screen, if at all.
- Avoid: several accent colours at once, pastel collages, neon, gradients, flex imagery.

## Facts and boundaries
- Never invent facts about me: weights, body stats, routines, places or numbers come from me or `live/status.md`.
- Private unless I approve per post: salary, net worth, savings, investing amounts, my address or gym location.
- Body and progress numbers (weights lifted, body weight) only when I give them for that post.
- No medical or nutrition claims as advice; a fitness reel with a health claim ends with "What worked for me, not advice."
- A reel that shows a € / $ / £ amount is a money reel for the engine: its end card carries "My own record, not advice."

## On camera
- Phone at eye level, front camera for talking, 4K 30 fps, HDR off, window light in front.
- Face centre about 45 % from the top, so the top third stays free for text.
- Record the whole script on camera, 3–4 readings; b-roll on the back camera.

## Pipeline
Record → upload to `gs://by_subaandh/reels/<id>/takes/` (or `reels/<id>/takes/`) → Claude Code writes `reel.json` with
the `viral-short` skill → `npm run build` (whisperx transcript, line matching, pause cuts, voice chain, grade, studio
skin) → HyperFrames render (1080×1920, 30 fps) → mix, ≈ −14.5 LUFS → I watch it → push to the bucket and post.
