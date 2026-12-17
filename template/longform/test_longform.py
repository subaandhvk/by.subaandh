"""Tests for the long-form cut logic on hand-made word timings. Run: npm run test:long"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import edit  # noqa: E402
import style  # noqa: E402
from render import keep_expr, zoom_expr  # noqa: E402


def words(spec, t0=0.0, step=0.5, dur=0.3):
    """'Hello there.|PAUSE2|Next' → timed words; |PAUSEn| inserts n seconds of silence."""
    out, t = [], t0
    for tok in spec.split():
        if tok.startswith("|PAUSE"):
            t += float(tok[6:-1])
            continue
        out.append({"word": tok, "start": round(t, 3), "end": round(t + dur, 3)})
        t += step
    return out


class Sentences(unittest.TestCase):
    def test_split_on_punctuation_and_long_pauses(self):
        s = edit.split_sentences([words("Hello there. How are |PAUSE2| you doing")])
        self.assertEqual([x.text() for x in s], ["Hello there.", "How are", "you doing"])
        self.assertEqual([x.id for x in s], [1, 2, 3])

    def test_ids_continue_across_files(self):
        s = edit.split_sentences([words("One."), words("Two. Three.")])
        self.assertEqual([(x.id, x.file) for x in s], [(1, 0), (2, 1), (3, 1)])

    def test_retake_keeps_the_last_one(self):
        s = edit.mark_retakes(edit.split_sentences([words(
            "Today I show you my budget. Today I show you my monthly budget. Rent comes first.")]))
        self.assertEqual([x.keep for x in s], [False, True, True])
        self.assertIn("retake", s[0].reason)

    def test_false_start(self):
        s = edit.mark_retakes(edit.split_sentences([words("So the thing. So the thing is my rent went up.")]))
        self.assertEqual([x.keep for x in s], [False, True])

    def test_different_lines_are_kept(self):
        s = edit.mark_retakes(edit.split_sentences([words("I live in Paris. I work in AI. I run on weekends.")]))
        self.assertTrue(all(x.keep for x in s))

    def test_repeated_phrase_inside_a_line(self):
        s = edit.mark_retakes(edit.split_sentences([words("So the, so the second part is food.")]))
        self.assertEqual(s[0].text(), "~~So~~ ~~the,~~ so the second part is food.")
        self.assertTrue(s[0].keep)
        sp = edit.intervals(s, 30)[0]
        self.assertGreaterEqual(sp[0][0], 1.0 - edit.PAD_IN - 1 / 30)   # starts at the second "so"

    def test_single_repeated_word_is_kept(self):
        s = edit.mark_retakes(edit.split_sentences([words("I know that that works.")]))
        self.assertNotIn("~~", s[0].text())

    def test_filler_only_line_is_cut(self):
        s = edit.mark_retakes(edit.split_sentences([words("Um. Real line here.")]))
        self.assertEqual([x.keep for x in s], [False, True])


class Intervals(unittest.TestCase):
    def spans(self, spec, fps=30):
        s = edit.mark_retakes(edit.split_sentences([words(spec)]))
        return s, edit.intervals(s, fps).get(0, [])

    def test_filler_is_cut_even_without_a_pause(self):
        _, sp = self.spans("I um think so.")
        self.assertEqual(len(sp), 2)                  # "I" | "think so."
        um = (0.5, 0.8)
        self.assertTrue(all(b <= um[0] + 0.05 or a >= um[1] - 0.05 for a, b in sp))

    def test_long_pause_is_shortened(self):
        _, sp = self.spans("First part |PAUSE3| second part.")
        self.assertEqual(len(sp), 2)
        # Silence kept around the cut adds up to about KEEP_PAUSE (plus frame rounding).
        silence = (sp[0][1] - (0.5 + 0.3)) + ((4.0) - sp[1][0])
        self.assertAlmostEqual(silence, edit.KEEP_PAUSE, delta=2 / 30)

    def test_short_pauses_stay(self):
        _, sp = self.spans("One two three four.")
        self.assertEqual(len(sp), 1)

    def test_unticked_line_is_cut(self):
        s, _ = self.spans("Keep this. Drop this. Keep that.")
        s[1].keep = False
        sp = edit.intervals(s, 30)[0]
        self.assertEqual(len(sp), 2)

    def test_spans_are_whole_frames(self):
        _, sp = self.spans("Some words |PAUSE2| more words.")
        for a, b in sp:
            self.assertAlmostEqual(a * 30, round(a * 30), places=6)
            self.assertAlmostEqual(b * 30, round(b * 30), places=6)

    def test_remap_and_offsets(self):
        sp = {0: [(0.0, 1.0), (3.0, 4.0)], 1: [(0.5, 1.5)]}
        offs, total = edit.file_offsets(sp, 2)
        self.assertEqual((offs, total), ({0: 0.0, 1: 2.0}, 3.0))
        self.assertEqual(edit.remap((0, 3.5), sp, offs), 1.5)
        self.assertEqual(edit.remap((1, 1.0), sp, offs), 2.5)
        self.assertIsNone(edit.remap((0, 2.0), sp, offs))


class EditMarkdown(unittest.TestCase):
    def setUp(self):
        self.s = edit.mark_retakes(edit.split_sentences([words(
            "Hi there. Today I show you my budget. Today I show you my monthly budget. Rent comes um first.")]))
        sp = edit.intervals(self.s, 30)
        self.md = edit.render_md("Test", self.s, ["camera/A001.mov"], edit.stats(self.s, sp, [20.0]))

    def test_round_trip(self):
        self.assertIn("- [ ] `00:01.0` Today I show you my budget.", self.md)
        self.assertIn("~~um~~", self.md)
        fresh = edit.mark_retakes(edit.split_sentences([words(
            "Hi there. Today I show you my budget. Today I show you my monthly budget. Rent comes um first.")]))
        self.assertEqual(edit.apply_md(self.md, fresh), [])
        self.assertEqual([x.keep for x in fresh], [x.keep for x in self.s])

    def test_owner_edits_and_chapters(self):
        md = self.md.replace("- [x] `00:00.0` Hi there.", "## Intro\n- [ ] `00:00.0` Hi there.")
        md = "\n".join(("## Rent\n" + l) if "` Rent comes" in l else l for l in md.splitlines())
        fresh = edit.mark_retakes(edit.split_sentences([words(
            "Hi there. Today I show you my budget. Today I show you my monthly budget. Rent comes um first.")]))
        self.assertEqual(edit.apply_md(md, fresh), [])
        self.assertFalse(fresh[0].keep)
        self.assertEqual((fresh[0].chapter, fresh[3].chapter), ("Intro", "Rent"))
        sp = edit.intervals(fresh, 30)
        offs, total = edit.file_offsets(sp, 1)
        chs = edit.chapters(fresh, sp, offs)
        self.assertEqual(chs[0], (0.0, "Intro"))       # first chapter always at 0:00
        self.assertEqual([c[1] for c in chs], ["Intro", "Rent"])
        self.assertTrue(edit.chapter_problems(chs, total))   # fewer than 3 chapters → warned

    def test_missing_lines_are_reported(self):
        md = "\n".join(l for l in self.md.splitlines() if "<!-- s2" not in l)
        self.assertTrue(edit.apply_md(md, self.s))

    def test_captions(self):
        sp = edit.intervals(self.s, 30)
        offs, _ = edit.file_offsets(sp, 1)
        srt = edit.captions(self.s, sp, offs)
        self.assertTrue(srt.startswith("1\n00:00:00,"))
        self.assertNotIn("um", srt.split())
        self.assertNotIn("Today I show you my budget.\n", srt)   # the unticked retake is not captioned

    def test_transcript_order_gives_one_part_per_recording(self):
        s = edit.mark_retakes(edit.split_sentences([words("One. Two. Three."), words("Four. Five.")]))
        md = edit.render_md("T", s, ["camera/A.mov", "camera/B.mov"], edit.stats(s, edit.intervals(s, 30), [9, 9]))
        self.assertEqual(edit.apply_md(md, s), [])
        seq, src = edit.sequence(s)
        self.assertEqual(src, [0, 1])
        self.assertEqual([(x.id, x.file) for x in seq], [(1, 0), (2, 0), (3, 0), (4, 1), (5, 1)])

    def test_line_moved_from_another_recording(self):
        s = edit.mark_retakes(edit.split_sentences([words("One. Two. Three."), words("Better two. Five.")]))
        md = edit.render_md("T", s, ["camera/A.mov", "camera/B.mov"], edit.stats(s, edit.intervals(s, 30), [9, 9]))
        lines = md.splitlines()
        moved = next(l for l in lines if "<!-- s4" in l)
        lines.remove(moved)
        out = []
        for l in lines:
            if "<!-- s2" in l:
                l = l.replace("- [x]", "- [ ]")              # take A's line 2 is dropped…
                out += [l, moved]                             # …and take B's version plays in its place
            elif "<!-- s5" in l:
                out.append(l.replace("- [x]", "- [ ]"))
            else:
                out.append(l)
        self.assertEqual(edit.apply_md("\n".join(out), s), [])
        seq, src = edit.sequence(s)
        self.assertEqual(src, [0, 1, 0])                      # A, then B's line, then back to A
        kept = [(x.id, x.file) for x in seq if x.keep]
        self.assertEqual(kept, [(1, 0), (4, 1), (3, 2)])
        sp = edit.intervals(seq, 30)
        self.assertEqual(sorted(sp), [0, 1, 2])
        offs, total = edit.file_offsets(sp, len(src))
        self.assertLess(offs[0], offs[1])
        self.assertLess(offs[1], offs[2])

    def test_split_starts_a_new_part(self):
        s = edit.mark_retakes(edit.split_sentences([words("One. Two. Three.")]))
        md = edit.render_md("T", s, ["camera/A.mov"], edit.stats(s, edit.intervals(s, 30), [9]))
        md = md.replace("<!-- s2 -->", "<!-- s2 -->\n> split: here")
        self.assertEqual(edit.apply_md(md, s), [])
        seq, src = edit.sequence(s)
        self.assertEqual(src, [0, 0])
        self.assertEqual([x.file for x in seq], [0, 1, 1])

    def test_line_twice_is_an_error(self):
        md = self.md + "- [x] `00:00.0` Hi there. <!-- s1 -->\n"
        self.assertTrue(any("twice" in p for p in edit.apply_md(md, self.s)))

    def test_cold_open_before_first_chapter(self):
        md = "\n".join(("## Rent\n" + l) if "` Rent comes" in l else l for l in self.md.splitlines())
        fresh = edit.mark_retakes(edit.split_sentences([words(
            "Hi there. Today I show you my budget. Today I show you my monthly budget. Rent comes um first.")]))
        self.assertEqual(edit.apply_md(md, fresh), [])
        sp = edit.intervals(fresh, 30)
        offs, _ = edit.file_offsets(sp, 1)
        chs = edit.chapters(fresh, sp, offs)
        self.assertEqual([c[1] for c in chs], ["Intro", "Rent"])   # an Intro at 0:00, Rent keeps its own time
        self.assertEqual(chs[0][0], 0.0)
        self.assertGreater(chs[1][0], 1.0)
        ov, _ = edit.overlays(fresh, sp, offs, chs, style.DEFAULT)
        cards = [c for o in ov.values() for c in o["chapters"]]
        self.assertEqual([(c[2], c[3]) for c in cards], [(1, "Rent")])   # no card for the added Intro

    def test_youtube_chapter_format(self):
        self.assertEqual(edit.youtube_chapters([(0, "Intro"), (75.4, "Rent"), (3725, "End")]),
                         "00:00 Intro\n01:15 Rent\n1:02:05 End\n")


class Graphics(unittest.TestCase):
    TEXT = "Intro line here. Um, the rent part. Food is the next cost. And that is all."

    def setUp(self):
        self.s = edit.mark_retakes(edit.split_sentences([words(self.TEXT)]))
        md = edit.render_md("T", self.s, ["camera/A.mov"], edit.stats(self.s, edit.intervals(self.s, 30), [10.0]))
        md = md.replace("- [x] `00:00.0` Intro", "## Start\n- [x] `00:00.0` Intro")
        lines = md.splitlines()
        i = next(k for k, l in enumerate(lines) if "Food is" in l)
        lines[i + 1:i + 1] = ["> card: €12,400 a year", "> broll: food.mov"]
        self.md = "\n".join(lines)
        self.fresh = edit.mark_retakes(edit.split_sentences([words(self.TEXT)]))
        self.assertEqual(edit.apply_md(self.md, self.fresh), [])

    def test_markers_attach_to_the_line_above(self):
        food = next(x for x in self.fresh if "Food" in x.text())
        self.assertEqual((food.cards, food.broll), (["€12,400 a year"], "food.mov"))
        self.assertTrue(all(not x.cards and not x.broll for x in self.fresh if x is not food))

    def test_overlay_times_follow_the_cut(self):
        sp = edit.intervals(self.fresh, 30)
        offs, _ = edit.file_offsets(sp, 1)
        chs = edit.chapters(self.fresh, sp, offs)
        ov, notes = edit.overlays(self.fresh, sp, offs, chs, style.DEFAULT)
        food = next(x for x in self.fresh if "Food" in x.text())
        t_food = edit.remap((0, food.words[0]["start"]), sp, offs)
        self.assertEqual(ov[0]["chapters"][0][:3], (0.0, 2.0, 1))
        self.assertAlmostEqual(ov[0]["cards"][0][0], t_food, places=3)          # not under a chapter card: on time
        self.assertEqual(ov[0]["cards"][0][2], "€12,400 a year")
        a, d, name = ov[0]["cutaways"][0]
        self.assertAlmostEqual(a, t_food, places=3)
        self.assertEqual(name, "food.mov")
        self.assertAlmostEqual(d, food.words[-1]["end"] - food.words[0]["start"] + 0.15, delta=0.05)
        self.assertEqual(notes, [])

    def test_lower_third_waits_for_a_chapter_card(self):
        md = self.md.replace("> card: €12,400 a year", "").replace("- [x] `00:00.0` Intro", "- [x] `00:00.0` Intro")
        lines = md.splitlines()
        i = next(k for k, l in enumerate(lines) if "Intro line" in l)
        lines.insert(i + 1, "> card: said during the chapter card")
        fresh = edit.mark_retakes(edit.split_sentences([words(self.TEXT)]))
        self.assertEqual(edit.apply_md("\n".join(lines), fresh), [])
        sp = edit.intervals(fresh, 30)
        offs, _ = edit.file_offsets(sp, 1)
        ov, _ = edit.overlays(fresh, sp, offs, edit.chapters(fresh, sp, offs), style.DEFAULT)
        self.assertAlmostEqual(ov[0]["cards"][0][0], 2.2, places=3)   # chapter card 0–2 s, then 0.2 s gap

    def test_word_anchor_pop_and_minimum_time(self):
        md = self.md.replace("> card: €12,400 a year", "> card: €12,400 a year @ next cost\n> pop: Food @ food")
        md = md.replace("> broll: food.mov", "> broll: food.mov @ next 5s")
        fresh = edit.mark_retakes(edit.split_sentences([words(self.TEXT)]))
        self.assertEqual(edit.apply_md(md, fresh), [])
        sp = edit.intervals(fresh, 30)
        offs, _ = edit.file_offsets(sp, 1)
        ov, notes = edit.overlays(fresh, sp, offs, [], style.DEFAULT)
        food = next(x for x in fresh if "Food" in x.text())
        t = lambda i: edit.remap((0, food.words[i]["start"]), sp, offs)
        self.assertAlmostEqual(ov[0]["cards"][0][0], t(3), places=3)        # "next" is the 4th word
        self.assertAlmostEqual(ov[0]["pops"][0][0], t(0), places=3)
        self.assertEqual(ov[0]["pops"][0][2], "Food")
        a, d, name = ov[0]["cutaways"][0]
        self.assertAlmostEqual(a, t(3), places=3)
        self.assertAlmostEqual(a + d, min(a + 5.0, sum(y - x for x, y in sp[0])), places=2)   # 5 s, or to the end
        self.assertEqual(notes, [])

    def test_note_marker_with_its_own_length(self):
        md = self.md.replace("> card: €12,400 a year", "> note: Watch at 1.5× 5s\n> note: Short one")
        fresh = edit.mark_retakes(edit.split_sentences([words(self.TEXT)]))
        self.assertEqual(edit.apply_md(md, fresh), [])
        sp = edit.intervals(fresh, 30)
        offs, _ = edit.file_offsets(sp, 1)
        ov, _ = edit.overlays(fresh, sp, offs, [], style.DEFAULT)
        total = sum(y - x for x, y in sp[0])
        (a1, d1, t1), (a2, d2, t2) = ov[0]["notes"]
        self.assertEqual((t1, t2), ("Watch at 1.5×", "Short one"))
        self.assertAlmostEqual(d1, min(5.0, total - a1), places=3)
        self.assertAlmostEqual(d2, min(edit.NOTE_S, total - a2), places=3)

    def test_pop_ups_never_overlap(self):
        md = self.md.replace("> card: €12,400 a year", "> pop: Food @ food\n> pop: Cost @ cost").replace("> broll: food.mov", "")
        fresh = edit.mark_retakes(edit.split_sentences([words(self.TEXT)]))
        self.assertEqual(edit.apply_md(md, fresh), [])
        sp = edit.intervals(fresh, 30)
        offs, _ = edit.file_offsets(sp, 1)
        ov, _ = edit.overlays(fresh, sp, offs, [], style.DEFAULT)
        (a1, d1, _), (a2, _, _) = ov[0]["pops"]
        self.assertLessEqual(a1 + d1, a2)

    def test_minimum_cutaway_time_pushes_the_next(self):
        st = style.resolve({"cards": {"cutaway_min_s": 3.0}})
        md = self.md.replace("> card: €12,400 a year", "")
        lines = md.splitlines()
        i = next(k for k, l in enumerate(lines) if "And that is all" in l)
        lines.insert(i + 1, "> broll: end.mov")
        fresh = edit.mark_retakes(edit.split_sentences([words(self.TEXT)]))
        self.assertEqual(edit.apply_md("\n".join(lines), fresh), [])
        sp = edit.intervals(fresh, 30)
        offs, _ = edit.file_offsets(sp, 1)
        ov, notes = edit.overlays(fresh, sp, offs, [], st)
        (a1, d1, _), (a2, d2, _) = ov[0]["cutaways"]
        self.assertGreaterEqual(d1, 3.0 - 1e-6)
        self.assertGreaterEqual(a2, a1 + d1 - 1e-3)

    def test_struck_word_is_cut(self):
        md = self.md.replace("Food is the next cost.", "Food is the ~~next~~ cost.")
        fresh = edit.mark_retakes(edit.split_sentences([words(self.TEXT)]))
        self.assertEqual(edit.apply_md(md, fresh), [])
        food = next(x for x in fresh if "Food" in x.text())
        self.assertEqual(food.spoken(), ["food", "is", "the", "cost"])
        bad = self.md.replace("Food is the next cost.", "Food is the cost.")
        self.assertTrue(edit.apply_md(bad, edit.mark_retakes(edit.split_sentences([words(self.TEXT)]))))

    def test_pause_keeps_the_natural_silence(self):
        text = "First line here. |PAUSE2| Second line."
        s = edit.mark_retakes(edit.split_sentences([words(text)]))
        plain = edit.intervals(s, 30)[0]
        s[0].pause = 1.5
        held = edit.intervals(s, 30)[0]
        kept = lambda sp: sum(b - a for a, b in sp)
        self.assertAlmostEqual(kept(held) - kept(plain), 1.5 - edit.KEEP_PAUSE, delta=2 / 30)

    def test_square_layout_is_always_covered(self):
        md = self.md.replace("> card: €12,400 a year", "")
        lines = md.splitlines()
        i = next(k for k, l in enumerate(lines) if "Intro line" in l)
        lines[i + 1:i + 1] = ["> blur: on"]
        j = next(k for k, l in enumerate(lines) if "Um, the rent" in l or "the rent part" in l)
        lines[j + 1:j + 1] = ["> layout: pip", "> broll: rent.mp4"]
        k = next(k for k, l in enumerate(lines) if "And that is all" in l)
        lines[k + 1:k + 1] = ["> layout: full"]
        fresh = edit.mark_retakes(edit.split_sentences([words(self.TEXT)]))
        self.assertEqual(edit.apply_md("\n".join(lines), fresh), [])
        sp = edit.intervals(fresh, 30)
        offs, _ = edit.file_offsets(sp, 1)
        ov, notes = edit.overlays(fresh, sp, offs, [], style.DEFAULT)
        (x, y), = ov[0]["pip"]
        last = next(f for f in fresh if "And that is all" in f.text())
        self.assertAlmostEqual(y, edit.remap((0, last.words[0]["start"]), sp, offs), places=3)
        cuts = ov[0]["cutaways"]
        self.assertEqual([c[2] for c in cuts], ["rent.mp4", "food.mov"])
        self.assertAlmostEqual(cuts[0][0] + cuts[0][1], cuts[1][0], places=3)   # held until the next graphic
        self.assertAlmostEqual(cuts[1][0] + cuts[1][1], y, places=3)            # and the last one until the layout ends
        self.assertTrue(ov[0]["blur"])

    def test_square_layout_carries_a_graphic_into_the_next_part(self):
        s = edit.mark_retakes(edit.split_sentences([words("One line here. Two lines here."), words("Three lines here.")]))
        md = edit.render_md("T", s, ["camera/A.mov", "camera/B.mov"], edit.stats(s, edit.intervals(s, 30), [9, 9]))
        md = md.replace("<!-- s1 -->", "<!-- s1 -->\n> layout: pip\n> broll: chart.mp4")
        self.assertEqual(edit.apply_md(md, s), [])
        seq, src = edit.sequence(s)
        sp = edit.intervals(seq, 30)
        offs, _ = edit.file_offsets(sp, len(src))
        ov, notes = edit.overlays(seq, sp, offs, [], style.DEFAULT)
        carried = ov[1]["cutaways"][0]
        self.assertEqual(carried[2], "chart.mp4")
        self.assertAlmostEqual(carried[0], 0.0, places=3)
        self.assertGreater(carried[3], 0)                  # continues from where it had got to

    def test_marker_problems(self):
        self.assertTrue(edit.apply_md("> card: orphan\n" + self.md, self.fresh))
        doubled = self.md.replace("> broll: food.mov", "> broll: food.mov\n> broll: other.mov")
        self.assertTrue(edit.apply_md(doubled, self.fresh))


class Motion(unittest.TestCase):
    def test_accent_words(self):
        import motion
        self.assertEqual(motion.words_of("Your sheet is *lying* to you"),
                         [("Your", False), ("sheet", False), ("is", False), ("lying", True), ("to", False), ("you", False)])
        self.assertEqual(motion.plain("Watch at *1.5×*"), "Watch at 1.5×")

    def test_overlay_frames_have_their_size_and_fade_out(self):
        import motion
        for kind, args in (("pop", ["No numbers. Just the *list*."]), ("chapter", [2, "Typing by hand"]),
                           ("card", ["Subaandh · AI engineer"]), ("note", ["Watch at *1.5×*"])):
            bw, bh, frame = motion.KINDS[kind](*args, 2.0, 1.0)
            self.assertEqual(frame(1.0).size, (bw, bh))
            self.assertEqual((bw % 2, bh % 2), (0, 0))
            self.assertEqual(frame(0.0).getextrema()[3][1] <= 200, True)    # nothing fully there on frame 0
            self.assertLess(frame(2.0).getextrema()[3][1], 30)              # gone by the end

    def test_recording_gains_level_each_take(self):
        import json as js
        import tempfile
        from render import recording_gains
        with tempfile.TemporaryDirectory() as d:
            parts = []
            for i, (li, du) in enumerate([(-19.0, 30), (-22.5, 5), (-19.2, 30)]):
                pth = Path(d) / f"{i}.mkv"
                pth.with_suffix(".lufs.json").write_text(js.dumps({"i": li, "d": du}))
                parts.append(pth)
            g = recording_gains(parts, [0, 1, 0], log=lambda *_: None)
        self.assertAlmostEqual(g[1] - g[0], 3.4, delta=0.05)      # the quiet take comes up to the others
        self.assertLess(abs(g[0]), 0.5)


class Expressions(unittest.TestCase):
    def test_select_expression(self):
        self.assertEqual(keep_expr([(1.0, 2.0), (3.0, 4.5)]), "gte(t,1.0000)*lt(t,2.0000)+gte(t,3.0000)*lt(t,4.5000)")


class Style(unittest.TestCase):
    def test_defaults_and_inline_changes(self):
        self.assertEqual(style.resolve(None), style.DEFAULT)
        s = style.resolve({"pause_keep": 0.25, "punch": {"zooms": [1.0, 1.15]}})
        self.assertEqual((s["pause_keep"], s["pause_max"]), (0.25, 0.7))
        self.assertEqual(s["punch"], {"zooms": [1.0, 1.15], "hold_min_s": 4.0, "center": [0.5, 0.38]})
        self.assertEqual(s["push"], {"after_s": 8.0, "zoom": 1.04})

    def test_invalid_settings_fail_loudly(self):
        for bad in ({"punch": {"zooms": [0.8]}}, {"pause_keep": 5}, {"tempo": 2}, {"punch": {"center": [2, 0]}},
                    {"push": {"zoom": 1.5}}, {"cards": {"chapter": "yes"}}, {"cards": {"lower_s": 30}}):
            with self.assertRaises(style.StyleError):
                style.resolve(bad)
        with self.assertRaises(style.StyleError):
            style.resolve("no-such-style")

    def test_rectangular_box(self):
        from render import pip_box
        q = style.resolve({"pip": {"corner": "right", "size": 0.276, "aspect": 1.333, "border": 2}})["pip"]
        pw, ph, m, b, x, y = pip_box(1920, 1080, q)
        self.assertEqual((pw, ph, b), (398, 298, 2))
        self.assertEqual((x + pw + 2 * b + m, y + ph + 2 * b + m), (1920, 1080))   # in the bottom-right corner
        self.assertEqual(pip_box(1920, 1080, style.DEFAULT["pip"])[:2], (324, 324))   # default: still a square
        with self.assertRaises(style.StyleError):
            style.resolve({"pip": {"aspect": 3}})

    def test_saved_style_with_changes(self):
        style.STYLES.mkdir(exist_ok=True)
        p = style.STYLES / "zz-test-style.json"
        try:
            p.write_text('{"style": {"pause_keep": 0.2, "punch": {"zooms": [1.0, 1.3], "hold_min_s": 4}}}')
            s = style.resolve({"base": "zz-test-style", "punch": {"hold_min_s": 3}})
            self.assertEqual((s["pause_keep"], s["punch"]["zooms"], s["punch"]["hold_min_s"]), (0.2, [1.0, 1.3], 3))
        finally:
            p.unlink(missing_ok=True)

    def test_framings_switch_only_after_the_hold(self):
        spans = {0: [(0, 3), (4, 4.5), (5, 5.5), (6, 9)], 1: [(0, 2), (3, 5)]}
        f = style.framings(spans, 2, [1.0, 1.2], 2.0)
        # 3 s wide → switch; two short close stretches (1 s total) stay close; then 3 s more close → switch …
        self.assertEqual(f, {0: [1.0, 1.2, 1.2, 1.2], 1: [1.0, 1.2]})
        self.assertEqual(style.framings(spans, 2, [1.0], 2.0), {0: [1.0] * 4, 1: [1.0, 1.0]})

    def test_zoom_expression(self):
        # 1 s wide (30 frames), 0.5 s close (15 frames), 1 s wide
        self.assertEqual(zoom_expr([(0, 1), (2, 2.5), (3, 4)], [1.0, 1.2, 1.0]), "1.0000+0.2000*between(in,30,44)")
        self.assertEqual(zoom_expr([(0, 1)], [1.0]), "1.0000")

    def test_push_on_long_stretches_only(self):
        e = zoom_expr([(0, 10), (11, 12)], [1.0, 1.15], {"after_s": 8, "zoom": 1.04})
        # 10 s wide stretch (300 frames) pushes 1.0 → 1.04; the 1 s close stretch does not push.
        self.assertEqual(e, "1.0000+0.04000*(in-0)/299*between(in,0,299)+0.1500*between(in,300,329)")
        self.assertEqual(zoom_expr([(0, 10)], [1.0], {"after_s": 0, "zoom": 1.04}), "1.0000")



class ChartOptions(unittest.TestCase):
    ROWS = [("Jan 2025", 100.0), ("Feb 2025", 90.0), ("Mar 2025", 120.0), ("Apr 2025", 130.0)]

    def test_marks_and_window_draw_and_leave_plain_charts_alone(self):
        import graphics as G
        plain = {"type": "chart", "label": False}
        self.assertEqual(G.chart_frame(plain, self.ROWS, 3.0).tobytes(),
                         G.chart_frame(dict(plain, marks=[]), self.ROWS, 3.0).tobytes())
        marked = G.chart_frame(dict(plain, marks=["Feb 2025"]), self.ROWS, 3.0)
        self.assertNotEqual(marked.tobytes(), G.chart_frame(plain, self.ROWS, 3.0).tobytes())
        close = G.chart_frame(dict(plain, window=["Feb 2025", "Apr 2025"], y_min=80, y_max=140), self.ROWS, 3.0)
        self.assertEqual(close.size, (G.W * G.S, G.H * G.S))

    def test_bad_rows_fail_loudly(self):
        import json, tempfile
        import graphics as G
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            (d / "d.csv").write_text("month,total\n" + "\n".join(f"{m},{v:.0f}" for m, v in self.ROWS) + "\n")
            for bad in ({"marks": ["May 2025"]}, {"window": ["Mar 2025", "Jan 2025"]}):
                (d / "graphics.json").write_text(json.dumps({"clips": {"c": dict({"type": "chart", "data": "d.csv"}, **bad)}}))
                with self.assertRaises(G.GraphicsError):
                    G.build(d, log=lambda *_: None)


class CameraCorrection(unittest.TestCase):
    def test_off_by_default_and_validated(self):
        import render
        self.assertIsNone(style.resolve(None)["camera"])
        self.assertIsNone(render.camera_fix(None))
        s = style.resolve({"base": "talk-explainer", "camera": {"balance": [0.95, 1.0, 1.04], "lift": 0.04, "saturation": 0.95}})
        f = render.camera_fix(s["camera"])
        self.assertIn("colorchannelmixer=rr=0.95:gg=1.0:bb=1.04", f)
        self.assertIn("curves=all='0/0 0.35/0.390 1/1'", f)
        self.assertIn("eq=saturation=0.95", f)
        for bad in ({"balance": [2, 1, 1]}, {"lift": 0.5}, {"tint": 1}):
            with self.assertRaises(style.StyleError):
                style.resolve({"base": "talk-explainer", "camera": bad})

    def test_note_position(self):
        self.assertEqual(style.resolve(None)["cards"]["note_pos"], "top_right")
        self.assertEqual(style.resolve("talk-explainer")["cards"]["note_pos"], "bottom")
        with self.assertRaises(style.StyleError):
            style.resolve({"base": "talk-explainer", "cards": {"note_pos": "middle"}})

    def test_face_follows_the_zoom(self):
        import render
        self.assertEqual(render.face_in_frame((0.5, 0.4, 0.2), 1.0, (0.3, 0.1)), (0.5, 0.4, 0.2))
        x, y, h = render.face_in_frame((0.539, 0.333, 0.228), 1.25, (0.67, 0.08))
        self.assertAlmostEqual(x, 0.5063, places=3)
        self.assertAlmostEqual(y, 0.3963, places=3)
        self.assertAlmostEqual(h, 0.285, places=3)


if __name__ == "__main__":
    unittest.main()
