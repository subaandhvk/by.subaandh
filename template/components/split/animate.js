ReelKit.register("split", {
  mount(el, beat, kit) {
    const p = beat.props;
    el.querySelector('[data-slot="kicker"]').textContent = p.kicker || "";
    const line = el.querySelector('[data-slot="text"]');
    const italic = p.italic_word, gold = !italic && p.gold_word;
    if (p.build && beat.build_times) {
      // One span per word (the same split as timeline.mjs buildTimes), so each can appear when it is said.
      const t = String(p.text), em = italic || gold;
      const at = em ? t.toLowerCase().indexOf(String(em).toLowerCase()) : -1;
      line.innerHTML = t.split(/(\s+)/).reduce((acc, tok) => {
        const i = acc.i; acc.i += tok.length;
        if (!tok || /^\s+$/.test(tok)) { acc.html += tok; return acc; }
        const inside = at >= 0 && i < at + em.length && i + tok.length > at;
        acc.html += `<span class="w${inside ? (italic ? " accent" : " gold") : ""}">${kit.esc(tok)}</span>`;
        return acc;
      }, { i: 0, html: "" }).html;
    } else {
      line.innerHTML = gold ? kit.emphasize(p.text, gold, "gold") : kit.emphasize(p.text, italic, "accent");
    }
    const icons = window.ReelIcons || {};
    el.querySelector('[data-slot="chips"]').innerHTML = (p.items || [])
      .map((it) => `<div class="chip"><i>${icons[it.icon] || ""}</i><span>${kit.esc(it.label)}</span></div>`).join("");
    // Keep the face about 47 % down the panel (hair clear of the seam): the panel shows a 960 px band of the 1920 px take.
    const f = beat.face_box;
    if (f) {
      const pos = Math.max(0, Math.min(100, ((f.cy * 1920 - 0.47 * 960) / 960) * 100));
      kit.q(beat, ".panel video").forEach((v) => { v.style.objectPosition = `50% ${pos.toFixed(1)}%`; });
    }
  },
  animate(tl, el, beat, kit) {
    const t = beat.start;
    // The face panel rises in from the bottom and the seam draws across: a slow move in place of a cut.
    // After a cut from another split beat ("transition_in": "cut") the panel is already up: it stays, no second rise.
    if (beat.transition_in !== "cut") tl.fromTo(kit.q(beat, ".panel"), { y: 960 }, { y: 0, duration: 0.6, ease: "power3.out" }, t);
    // After a cut the panel snaps into place at the beat start (it must stay parked below the frame until then: the
    // panel copies sit in untimed layers above earlier beats, and an opaque one would cover their faces).
    else tl.fromTo(kit.q(beat, ".panel"), { y: 960 }, { y: 0, duration: 0.01 }, beat.start);
    tl.fromTo(el.querySelector(".seam"), { scaleX: 0 }, { scaleX: 1, duration: 0.6, ease: "power2.out" }, t + 0.25);
    if (beat.props.kicker) tl.fromTo(el.querySelector(".kicker"), { opacity: 0 }, { opacity: 1, duration: 0.4 }, t + 0.1);
    const line = el.querySelector(".line");
    const words = line.querySelectorAll(".w");
    if (words.length && beat.build_times) {
      words.forEach((w, i) => tl.fromTo(w, { opacity: 0, y: 14 }, { opacity: 1, y: 0, duration: 0.22, ease: "power2.out" }, beat.build_times[i]));
    } else {
      tl.fromTo(line, { opacity: 0, y: 24 }, { opacity: 1, y: 0, duration: 0.4, ease: "power2.out" }, t + 0.15);
    }
    el.querySelectorAll(".chip").forEach((c, i) => {
      const at = beat.item_times ? beat.item_times[i] : t + 0.6 + i * 0.4;
      tl.fromTo(c, { opacity: 0, y: 18, scale: 0.94 }, { opacity: 1, y: 0, scale: 1, duration: 0.45, ease: "power3.out" }, at);
    });
  },
});
