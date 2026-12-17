ReelKit.register("end_card", {
  mount(el, beat, kit) {
    const p = beat.props;
    el.querySelector('[data-slot="text"]').innerHTML = kit.emphasize(p.text, p.gold_word, "gold");
    el.querySelector('[data-slot="tag"]').textContent = p.tag || "";
    el.querySelector('[data-slot="small_print"]').textContent = p.small_print || "";
    // "loop_end": the hook's first frame (a still of the take, timeline.mjs/build.mjs) with a copy of the hook as it
    // stands on frame 0, so the reel's last frame is its first and the replay runs on. Words still to come (build or
    // reveal) and marks (strike lines, tiles) are left out of the copy, as on frame 0.
    if (beat.loop) {
      const hook = document.querySelector("#beat-0 .layer");
      const loop = el.querySelector(".loop");
      // A chart opener has no still (frame null): its copy carries its own dark background.
      if (beat.loop.frame) loop.insertAdjacentHTML("afterbegin", `<img src="${kit.esc(beat.loop.frame)}" alt="">`);
      if (hook) {
        const copy = hook.cloneNode(true);
        copy.removeAttribute("id");
        copy.querySelectorAll(".mk-x, [data-slot=\"marks\"] > *").forEach((n) => n.remove());
        copy.querySelectorAll(".mk-struck").forEach((n) => { n.classList.remove("mk-struck"); n.style.opacity = ""; });
        const sub = copy.querySelector('[data-slot="subtext"]');
        if (sub) sub.style.opacity = "0";
        const h = (kit.reel.beats[0] || {}).props || {};
        if (h.build || h.reveal_s) copy.querySelectorAll('[data-slot="first_frame_text"] .w').forEach((w, i) => { w.style.opacity = i ? "0" : "1"; w.style.transform = ""; });
        loop.appendChild(copy);
      }
    }
  },
  animate(tl, el, beat) {
    const t = beat.start;
    tl.fromTo(el.querySelector(".t"), { opacity: 0, y: 24 }, { opacity: 1, y: 0, duration: 0.4, ease: "power2.out" }, t + 0.05);
    tl.fromTo(el.querySelector(".tag"), { opacity: 0 }, { opacity: 1, duration: 0.3 }, t + 0.3);
    // small_print is static from the first frame of the card so it is always readable.
    if (beat.loop) tl.fromTo(el.querySelector(".loop"), { opacity: 0 }, { opacity: 1, duration: 0.5, ease: "power1.inOut", immediateRender: false }, beat.loop.at);
  },
});
