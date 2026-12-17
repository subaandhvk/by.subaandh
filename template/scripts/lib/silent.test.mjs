// Tests for silent beats and b-roll clip options. Run: npm run test:pacing (node --test)
import test from "node:test";
import assert from "node:assert/strict";
import { buildTimeline } from "./timeline.mjs";
import { clipOptions } from "./reel.mjs";
import { crop916 } from "./media.mjs";

const textComp = { x: { audio: "vo", media: "broll", captions: true } };
const silentBeat = (i, d, clips, raw = {}) => ({
  index: i, type: "text", comp: textComp, props: { text: "x" }, silent: true, raw: { duration_s: d, ...raw },
  segments: [{ key: `b${i}`, broll: clips.map((c) => c.file), clips: clips.map(({ file, ...o }) => o), blur: false }],
});

test("silent beats last duration_s, carry no audio or captions, and pass clip options to b-roll", () => {
  const tl = buildTimeline({
    reel: { id: "t", pace: 3 },
    beats: [silentBeat(0, 2, [{ file: "a.mp4", in: 13, until: 15 }]), silentBeat(1, 7, [{ file: "a.mp4", in: 30, x: 0 }], { transition_in: "punch" })],
    lines: {}, audioDur: {},
  });
  assert.equal(tl.duration, 9);
  assert.equal(tl.audio.length, 0);
  assert.deepEqual(tl.beats.map((b) => b.captions.length), [0, 0]);
  assert.equal(tl.beats[0].broll[0].in, 13);
  assert.equal(tl.beats[0].broll[0].until, 15);
  assert.match(tl.beats[0].broll[0].out, /^media\/broll_0_0_0\.mp4$/);   // output path not clobbered by the out-point
  assert.equal(tl.beats[1].broll[0].x, 0);
  // A 7 s silent beat still changes picture on time at pace 3 (no words to land on).
  assert.ok(tl.beats[1].moments.length >= 1);
});

test("clip options: validated, out stored as until", () => {
  const errors = [];
  assert.deepEqual(clipOptions({ file: "a.mp4", in: 1, out: 2, x: 1 }, "w", errors), { in: 1, until: 2, x: 1 });
  assert.deepEqual(clipOptions("a.mp4", "w", errors), {});
  clipOptions({ file: "a.mp4", in: 5, out: 2, zoom: 0.5 }, "w", errors);
  assert.equal(errors.length, 2);
});

test("default crop is the centre 9:16 window", () => {
  assert.match(crop916(), /x='\(iw-ow\)\*0\.5':y='\(ih-oh\)\*0\.5'/);
  assert.match(crop916({ x: 0, zoom: 1.25 }), /\/1\.25\/2.*x='\(iw-ow\)\*0'/);
});
