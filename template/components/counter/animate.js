ReelKit.register("counter", {
  mount(el, beat, kit) {
    const p = beat.props;
    if (!beat.has_broll && !beat.face_under) el.querySelector(".c-counter").classList.add("solid");
    el.querySelector('[data-slot="label"]').innerHTML = kit.emphasize(p.label || "", p.italic_word, "accent");
    // Shrink very long numbers so they always fit inside the safe width.
    const longest = Math.max(kit.fmt(p.from, p.format).length, kit.fmt(p.to, p.format).length);
    if (longest > 7) el.querySelector(".n").style.fontSize = Math.round(190 * 7 / longest) + "px";
  },
  animate(tl, el, beat, kit) {
    const t = beat.sync_time, p = beat.props;
    tl.fromTo(el.querySelector(".n"), { scale: 0.9, opacity: 0 }, { scale: 1, opacity: 1, duration: 0.3 }, beat.start);
    // Land the count at least 0.5 s before the beat ends, so the final number is what the viewer sees at the cut.
    const dur = Math.min(1.4, Math.max(0.5, beat.end - t - 0.5));
    kit.countUp(tl, el.querySelector(".n"), p.from, p.to, t, dur, p.format, "power2.out");
    tl.fromTo(el.querySelector(".l"), { opacity: 0, y: 16 }, { opacity: 1, y: 0, duration: 0.35 }, t + 0.3);
  },
});
