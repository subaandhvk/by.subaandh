# Reference style: `ali-talking-head`

A talking head that stays on screen, with the words and the graphics laid over the shot.
Analysed 2026-12-03 from three vertical reels (720×1280). Structure, rhythm and layout only: no footage,
words, music, graphics or colours are copied. The videos themselves are in the bucket only, at
`references/ali-talking-head/`; they never go in the repo.

| file | length | what it is |
|---|---|---|
| `ali_abd_ref1.mp4` | 91.3 s | face on screen throughout; headline, building list, photo cards, counter, quote, CTA over it |
| `ali_ref2.mp4` | 69.3 s | face hook, then 33 s of full-screen collage graphics, then face with fast jump cuts and b-roll |
| `ali_ref3.mp4` | 82.3 s | face on screen throughout; headline, lower-third name, numbered tips, backgrounds swapped behind the speaker |

Settings the long-form engine can use are in `ali-talking-head.json` (per reference: `ali-ref1.json`,
`ali-ref2.json`, `ali-ref3.json`).

## Measured (by `npm run long -- analyze`)

| | ref 1 | ref 2 | ref 3 | `buffett-exception` (mine, 2 Dec) |
|---|---|---|---|---|
| speaker on screen | 93 % | 61 % | 100 % | 37 % of the face-led part |
| cuts per minute (scene cuts and punch-ins) | 13.8 | 7.8 | 17.5 | – |
| face sizes (punch levels) | 1.0 / 1.15 / 1.25 / 1.45 | 1.0 / 2.0 | 1.0 / 1.15 / 1.3 / 1.55 | 1.0 / 1.12 |
| a framing is held at least | 2.0 s | 1.5 s | 1.0 s | – |
| words per minute | 264 | 280 | 222 | 167 |
| 9 pauses in 10 are shorter than | 0.16 s | 0.28 s | 0.20 s | 0.47 s |
| face centre, from the top of the frame | 50 % | 36 % | 43 % | 38 % (hook take), 46 % (middle take) |
| face height, share of the frame | 23 % | 27 % | 20 % | 21–22 % |

Not measured: sound (music, effects), and how often the overlays change. The cut counts above do not include
overlay changes, so the picture changes more often than they say.

## The look (read off one frame a second and twelve larger stills)

Positions are fractions of the frame height, read off the stills, so they are approximate.

- **The face is the base layer.** Graphics go over the shot, not instead of it. Only ref 2 leaves the face for
  a long stretch (33 s of full-screen graphics).
- **Three zones.** Top third (about 10–33 %): headline, list, photo card. Middle (35–60 %): the face, kept
  clear. Chest (about 60–78 %): captions, and the occasional big figure.
- **The top of the frame is darkened** with a soft gradient whenever text sits there.
- **Captions on every line**, in a small rounded box at about 75 %: two to four words at a time, the word being
  said dark, the words still to come grey. They stay during graphics and b-roll.
- **Hook: text on frame 0**, above the head, built word by word as it is said. One number is set much larger,
  in a different typeface and colour. Captions start once the hook text is complete (about 4 s).
- **Text builds with the voice.** Words fade in as they are said; the words still to come are grey or soft.
- **Overlay types seen:** headline with one emphasised number or word; numbered list that grows and scrolls up
  as items are added; photo card (rounded square, about 45 % of the width) above the head; figure with a small
  label, counting through values, on the chest; quote in a soft shape; lower-third name with a cut-out photo;
  numbered tip (a small number above one sentence); CTA word in a pill at the end.
- **Overlays come and go.** In ref 1 an overlay is up for roughly two thirds of the time; the longest stretch
  with captions only is about 10 s.
- **Punch-ins instead of cutaways.** Three to four face sizes, changed at sentence starts; ref 2 also shifts
  the camera angle.
- **Tight speech.** Pauses are cut to about 0.2 s; the speech runs at 220–280 words a minute.
- **Ending:** a spoken CTA with one word to comment, shown in a pill. No end card.

## In my colours (`template/brand.css`), proposed

| in the reference | in mine |
|---|---|
| headline in condensed capitals or a serif | Poppins 700, white |
| the oversized number in the headline | gold, Poppins 700: the one gold of that screen |
| the emphasised word in a serif italic | Lora italic, cream: the one italic of that screen |
| pastel pinks, purples and teals; several colours at once | not used: white, cream, beige, taupe, one gold |
| caption box: white, with dark and grey words | caption box in `--bg`, current word white, words to come taupe |
| numbered list in a serif | numbers in beige, the current item white, earlier items beige at 60 % |
| photo card with a teal border | photo card with a thin cream border, warm grade |
| figure on the chest | `counter`, gold figure, taupe label |
| glow, blobs, sparkles, hand-drawn lettering, cut-out collages | not used: calm, no effects |
| top gradient | `--bg` gradient over the top third |

The one-gold and one-italic rules hold per screen, so a headline with a gold number has no gold elsewhere on
screen while it is up.

## What the reel engine does today, and what it would need

| needed for this style | today |
|---|---|
| face on screen for a whole line with text over it | yes: `"face": "under"` (2026-12-02) |
| text on the chest | yes: `text` with `"position": "lower"` |
| hook text on frame 0, word by word, gold word | yes: `face_hook` with `reveal_s`, `hook_gold_word` |
| one big word or figure over the face | yes: keyword cards |
| figure counting up over the face | yes: `counter` with `"face_under": true` |
| text in the top third, building with the voice | no |
| captions in a box with the current word highlighted | no: captions are plain white chunks at 62 % |
| list that grows over the face | no: `checklist` is a full-screen graphic |
| photo card above the head | no: b-roll is full screen |
| three or four punch levels on the face | no: reels alternate 1.0 and 1.12 |
| pauses tightened inside a line | no: reels cut by line; only long form trims pauses |

## What it asks of a recording

- The whole script on camera, face-led, with the face on screen close to all the time (the references:
  93–100 %; my default is 30 %).
- Framing: face centre at 43–50 % from the top, so the top third is free for text. My hook take sits at 38 %.
- A delivery that survives tight cutting: the references leave about 0.2 s between words.
