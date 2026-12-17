// Tests for pacing.mjs. Run: npm run test:pacing (node --test)
import test from "node:test";
import assert from "node:assert/strict";
import { addMoments, brollShots, faceStates, paceSettings, phraseStarts } from "./pacing.mjs";

const words = (from, to, step = 0.4) => Array.from({ length: Math.floor((to - from) / step) }, (_, k) =>
  ({ text: k % 4 === 3 ? "word." : "word", start: +(from + k * step).toFixed(3), end: +(from + k * step + 0.3).toFixed(3) }));

test("pace settings", () => {
  assert.deepEqual(paceSettings({}), { target: 2.5, max: 3, min: 1.25 });
  assert.equal(paceSettings({ pace: false }), null);
  assert.equal(paceSettings({ pace: 4 }).max, 4.5);
});

test("no picture lasts longer than the pace, none shorter than the minimum", () => {
  const pace = paceSettings({});
  const w = words(0, 12);
  const added = addMoments({ start: 0, end: 12, native: [0, 4.0], words: w, phrases: phraseStarts(w) }, pace);
  const all = [0, 4.0, ...added, 12].sort((a, b) => a - b);
  for (let i = 1; i < all.length; i++) {
    assert.ok(all[i] - all[i - 1] <= pace.max + 1e-9, `gap ${all[i - 1]}→${all[i]}`);
    assert.ok(all[i] - all[i - 1] >= pace.min - 1e-9 || all[i] === 4.0, `too short ${all[i - 1]}→${all[i]}`);
  }
  for (const t of added) assert.ok(w.some((x) => x.start === t), `${t} is a word start`);
});

test("a phrase start near the target wins over a slightly closer mid-phrase word", () => {
  const w = words(0, 8);                         // word starts every 0.4 s: 2.4 is closest to the 2.5 s target
  const added = addMoments({ start: 0, end: 8, native: [0], words: w, phrases: [0, 2.8, 5.6] }, paceSettings({}));
  assert.equal(added[0], 2.8);
});

test("pacing off adds nothing; short beats need nothing", () => {
  assert.deepEqual(addMoments({ start: 0, end: 9, native: [0], words: words(0, 9), phrases: [] }, null), []);
  assert.deepEqual(addMoments({ start: 0, end: 2.8, native: [0], words: words(0, 2.8), phrases: [] }, paceSettings({})), []);
});

test("one clip over three shots: reused, reframed, never repeating footage", () => {
  const r = brollShots(0, 7.5, 1, [2.5, 5]);
  assert.deepEqual(r.shots.map((s) => [s.clip, s.start, s.duration, s.media_start, s.scale, s.reused]),
    [[0, 0, 2.5, 0, 1, false], [0, 2.5, 2.5, 2.5, 1.15, true], [0, 5, 2.5, 5, 1, true]]);
  assert.deepEqual(r.files, [{ clip: 0, duration: 7.5 }]);
});

test("more clips than moments: clips share the line evenly, as before", () => {
  const r = brollShots(0, 6, 3, []);
  assert.deepEqual(r.shots.map((s) => [s.clip, s.start, s.duration]), [[0, 0, 2], [1, 2, 2], [2, 4, 2]]);
  assert.ok(r.shots.every((s) => !s.reused));
});

test("face-led: content whenever a number lands, face share kept near the target", () => {
  const acc = { face: 0, total: 0 };
  const st = faceStates(0, 10, [2.5, 5, 7.5], [5], 0.3, acc);
  assert.equal(st.find((s) => s.start === 5).face, false);           // the sync word shows the graphic
  const share = acc.face / acc.total;
  assert.ok(share > 0.15 && share < 0.55, `share ${share}`);
  assert.equal(st[0].face, true);                                    // nothing shown yet: start on the face
});

test("face-led: a line that opens on its sync word starts on the graphic, with no face flash before it", () => {
  const acc = { face: 0, total: 0 };
  const st = faceStates(10, 14, [10], [10.08], 0.3, acc);              // first word starts 80 ms into the line
  assert.equal(st[0].face, false);
  assert.equal(st[1].face, false);
  assert.equal(acc.face, 0);
  // A longer run-up before the sync word still goes to the face.
  const st2 = faceStates(10, 14, [10], [11.3], 0.3, { face: 0, total: 0 });
  assert.deepEqual(st2.map((s) => s.face), [true, false]);
});

test("face-led: a beat can force the face or the graphic for its whole length", () => {
  const acc = { face: 0, total: 0 };
  assert.deepEqual(faceStates(0, 6, [3], [], 0.3, acc, false).map((s) => s.face), [false, false]);   // would start on the face
  assert.equal(acc.face, 0);
  assert.deepEqual(faceStates(6, 12, [9], [9], 0.3, acc, true).map((s) => s.face), [true, true]);    // even on a sync word
  assert.equal(acc.face, 6);
  assert.equal(acc.total, 12);
});

import { pickKeyword } from "./pacing.mjs";
const line = (s, t0 = 10) => s.split(" ").map((text, k) => ({ text, start: t0 + k * 0.4, end: t0 + k * 0.4 + 0.3 }));

test("keyword: a listed phrase first, shown from when it is said", () => {
  const w = line("I keep a small notebook for every pull day session.");
  const k = pickKeyword(w, 10, 14, ["pull day", "notebook"]);
  // "pull" is the 8th word (12.8 s); the list order is the priority; the card ends 0.1 s before the face shot does.
  assert.deepEqual(k, { t: 12.8, end: 13.9, text: "pull day", kind: "word" });
});

test("keyword: a figure exactly as written, then proper names", () => {
  assert.equal(pickKeyword(line("That came to €12,400 this year."), 10, 14).text, "€12,400");
  assert.equal(pickKeyword(line("It rose by 25% overall."), 10, 14).kind, "number");
  assert.equal(pickKeyword(line("We moved to Lisbon in May."), 10, 14).text, "Lisbon");
  assert.equal(pickKeyword(line("Lisbon was great. I liked it."), 10, 14), null);     // sentence start and "I" are not names
});

test("keyword: must be said early enough in the face state to be read", () => {
  const w = line("A long line that ends with €500.");
  assert.equal(pickKeyword(w, 10, 12.6), null);                                       // €500 at 12.4: < 0.8 s left
  assert.equal(pickKeyword(w, 10, 14).end, 13.9);                                    // min(12.4 + 1.6, end − 0.1)
  assert.equal(pickKeyword(w, 10, 20).end, 14);                                      // a long face shot: 1.6 s
});

import { buildTimes } from "./timeline.mjs";

test("text that builds with the voice: each word when it is said, unsaid words with the next said one", () => {
  const said = "One of my exceptions was Mr. Warren Buffett.".split(" ").map((text, k) => ({ text, start: 10 + k * 0.3, end: 10.2 + k * 0.3 }));
  // "One" 10.0 · "exception:" matches "exceptions" 10.9 · "Warren" 11.8 · "Buffett" 12.1
  assert.deepEqual(buildTimes("One exception:\nWarren Buffett", said, 10), [10, 10.9, 11.8, 12.1]);
  // "Mom" is never said: it shows with the next said word; a trailing unsaid word follows 0.15 s later.
  assert.deepEqual(buildTimes("Mom Warren Buffett forever", said, 10), [11.8, 11.8, 12.1, 12.25]);
  // Never before the beat starts.
  assert.equal(buildTimes("One", said, 10.5)[0], 10.5);
});

import { zoomPlan, orbitRing } from "./pacing.mjs";

test("zoom plan: punch levels cycle through the reel, takes first then face states, like the old runtime", () => {
  const beats = [
    { start: 0, take: { circle: false }, moments: [{ t: 1, kind: "punch" }, { t: 2, kind: "punch" }], face_states: null },
    { start: 3, take: null, moments: [], face_states: [{ start: 3, face: true }, { start: 4, face: false }, { start: 5, face: true }] },
  ];
  const lv = zoomPlan(beats, [1.0, 1.15, 1.3]);
  assert.deepEqual(lv[0].map((z) => z.scale), [1, 1.15, 1.3]);         // reset to 1, then the next sizes
  assert.deepEqual(lv[1].map((z) => [z.t, z.scale]), [[3, 1.0], [5, 1.15]]);
  const def = zoomPlan(beats, null);
  assert.deepEqual(def[0].map((z) => z.scale), [1, 1.12, 1]);
  assert.deepEqual(def[1].map((z) => z.scale), [1, 1.12]);
  // "face": "under": every state reframes the face
  const under = zoomPlan([{ start: 0, moments: [], punch_under: true, face_states: [{ start: 0, face: false }, { start: 1, face: false }] }], [1, 1.2]);
  assert.deepEqual(under[0].map((z) => z.scale), [1.2, 1]);
});

test("head ring stays in frame, wider than the head, its front arc on the forehead above the eyes", () => {
  const f = { cx: 0.52, cy: 0.49, w: 0.55, h: 0.31 };
  const r = orbitRing(f);
  assert.ok(r.cx - r.rx - 48 >= 23 && r.cx + r.rx + 48 <= 1080 - 23, JSON.stringify(r));
  assert.ok(r.rx > r.head);
  const top = (f.cy - f.h / 2) * 1920, eyes = top + 0.3 * f.h * 1920;
  assert.ok(r.cy + r.ry < eyes, "front arc above the eyes");
  assert.ok(r.cy - r.ry > 220, "back arc below the top safe zone");
  // Wide logo pills at a 1.3 punch-in: still whole on screen after the layer scales about x = 540.
  const z = orbitRing(f, { half: 97, zoom: 1.3 });
  for (const x of [z.cx - z.rx, z.cx + z.rx]) {
    const sx = 540 + (x - 540) * 1.3;
    assert.ok(sx - 97 * 1.3 >= 23 && sx + 97 * 1.3 <= 1080 - 23, JSON.stringify({ z, sx }));
  }
});

import { pieMoment, pieValue, findWord } from "./timeline.mjs";

test("pie moment: 0.1 s after the sentence, the next line starts just before it ends, at least gap_s of room", () => {
  const words = [{ text: "only", start: 2.0, end: 2.4 }, { text: "3%", start: 2.57, end: 2.84 }, { text: "of", start: 2.85, end: 2.95 }];
  const w = findWord(words, "3%");
  assert.deepEqual(w, { start: 2.57, end: 2.84, next: 2.85 });
  const m = pieMoment(words[2], 3.2, { moment_s: 1.5, gap_s: 0.8 }, 0.35);
  assert.deepEqual(m.moment, { start: 3.05, duration: 1.5 });
  assert.equal(m.extra, 1.0);                                  // 3.05 + 1.5 − 0.35 − 3.2
  assert.equal(pieMoment(words[2], 3.2, { moment_s: 1.5, gap_s: 1.2 }, 0.35).extra, 1.2);   // never less than gap_s
  assert.equal(pieValue("14%"), 14);
  assert.equal(pieValue("€5k"), null);
});

test("a caption word holding several script words can be matched word by word", async () => {
  const { buildTimes, findSync } = await import("./timeline.mjs");
  const said = [{ text: "the", start: 1 }, { text: "money", start: 1.2 }, { text: "I lent,", said: "island,", start: 1.5, end: 1.9 },
                { text: "and", start: 2 }, { text: "India.", start: 3 }];
  assert.deepEqual(buildTimes("The money I lent India", said, 0), [0, 1.2, 1.5, 1.5, 3]);   // first word from the start
  assert.equal(findSync(said, "lent"), 1.5);
});
