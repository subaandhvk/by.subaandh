# AGENTS.md

For any coding agent or model working in this repo. The rules are the same whichever one you are.

Read these before changing anything:

1. `CLAUDE.md`: the account, the one editing style and the rules for editing. Despite the name, it applies to every agent.
2. `template/skills/viral-short/SKILL.md`: the workflow for a reel (`viral-short`).
3. `live/status.md`: posts made, figures approved, next up, results. Read it before any task that uses a number or
   refers to a past post.
4. `PROJECT.md` (who the owner is, brand, content rules) and `ENGINE.md` (what the code does today, next, limits).

`README.md` is the workflow for people: setup, commands, the scripts.

- Every reel is `viral-short`. Don't add a second look; a change to the style goes into its style file and skill,
  after the owner's OK.
- Media lives in `gs://by_subaandh` per reel (`npm run assets -- …`); builds pull what is missing. Pushing media,
  posting, and creating or changing cloud resources need the owner's go-ahead each time.
- When the owner says "update status: …", edit only `live/status.md`.
- When your change lands a feature, changes a reel's state, or finds or fixes a limit, update `ENGINE.md` in the
  same change.
