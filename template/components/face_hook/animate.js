(function () {
ReelKit.register("face_hook", {
  mount(el, beat, kit) {
    const p = beat.props;
    if (window.ReelMarks) ReelMarks.mount(el, beat, kit);   // graphics on spoken words (runtime/marks.js)
    const hook = el.querySelector('[data-slot="first_frame_text"]');
    // One span per word (so they can appear one by one, or a strike mark can find them); italic_word / hook_gold_word
    // style whole words. Also used when both are set (emphasize() takes one, so the italic was dropped before).
    if (p.reveal_s || p.build || (p.marks || []).some((m) => m.strike) || (p.hook_gold_word && p.italic_word)) {
      const bare = (s) => s.toLowerCase().replace(/^[^\p{L}\p{N}€$£]+|[^\p{L}\p{N}%]+$/gu, "");
      const match = (w, x) => x && x.toLowerCase().split(/\s+/).map(bare).includes(bare(w));
      hook.innerHTML = p.first_frame_text.split(/\s+/).map((w) => {
        const cls = match(w, p.hook_gold_word) ? "w gold" : match(w, p.italic_word) ? "w accent" : "w";
        return `<span class="${cls}">${kit.esc(w)}</span>`;
      }).join(" ");
    } else {
      hook.innerHTML = p.hook_gold_word
        ? kit.emphasize(p.first_frame_text, p.hook_gold_word, "gold")
        : kit.emphasize(p.first_frame_text, p.italic_word, "accent");
    }
    if (p.position === "center") hook.classList.add("center");
    if (p.stack && p.reveal_s) hook.classList.add("stack");
    if (p.big_gold) hook.classList.add("big-gold");
    el.querySelector('[data-slot="series_label"]').textContent = p.series_label || (kit.reel && kit.reel.series_label) || "";
    el.querySelector('[data-slot="subtext"]').innerHTML = p.subtext ? kit.emphasize(p.subtext, p.gold_word, "gold") : "";
  },
  animate(tl, el, beat, kit) {
    if (window.ReelMarks) ReelMarks.animate(tl, el, beat, kit, { headline: el.querySelector('[data-slot="first_frame_text"]') });
    // first_frame_text: NO tween on what frame 0 shows. With reveal_s the first word is there on frame 0
    // and each next word fades up reveal_s later.
    // With build the words follow the voice instead (beat.build_times, one per word), the first still on frame 0.
    const voice = beat.props.build && beat.build_times;
    if (beat.props.reveal_s || voice) {
      el.querySelectorAll('[data-slot="first_frame_text"] .w').forEach((w, i) => {
        if (i === 0) return;
        const at = voice ? Math.max(beat.start + 0.1, beat.build_times[i]) : beat.start + i * beat.props.reveal_s;
        if (beat.props.reveal_from === "top") {
          // Drops in from above and settles with a small overshoot; the gold word lands last, slightly larger first.
          const gold = w.classList.contains("gold");
          tl.set(w, { opacity: 0, y: -150, scale: gold ? 1.25 : 1 }, beat.start);
          tl.to(w, { opacity: 1, duration: 0.25, ease: "power1.in" }, at);
          tl.to(w, { y: 0, duration: 0.45, ease: "back.out(1.6)" }, at);
          if (gold) tl.to(w, { scale: 1, duration: 0.5, ease: "power2.out" }, at + 0.2);
        } else {
          tl.set(w, { opacity: 0, y: 18 }, beat.start);
          tl.to(w, { opacity: 1, y: 0, duration: 0.3, ease: "power2.out" }, at);
        }
      });
    }
    // The pie rises into the top third where the hook text sits: the text clears for it.
    const show = (beat.pie_shows || []).find((sh) => sh.start > beat.start && sh.start < beat.end);
    if (show) tl.to([el.querySelector('[data-slot="first_frame_text"]'), el.querySelector('[data-slot="series_label"]')], { opacity: 0, y: -16, duration: 0.4, ease: "power2.in" }, show.start - 0.4);
    const sub = el.querySelector('[data-slot="subtext"]');
    if (beat.props.subtext) {
      tl.fromTo(sub, { opacity: 0, y: 24 }, { opacity: 1, y: 0, duration: 0.4, ease: "power2.out" }, beat.sync_time);
    }
  },
});
})();
