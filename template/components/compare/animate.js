ReelKit.register("compare", {
  mount(el, beat, kit) {
    const p = beat.props;
    if (beat.has_broll || beat.face_under) el.querySelector(".c-compare").classList.add("over-broll");
    el.querySelector('[data-slot="title"]').innerHTML = kit.emphasize(p.title, p.italic_word, "accent");
    el.querySelector('[data-slot="caption"]').textContent = p.caption || "";
    const rows = el.querySelector('[data-slot="rows"]');
    // Rows exactly as given: same order, same count, bar width = pct of track (no rescaling).
    p.rows.forEach((r) => {
      rows.insertAdjacentHTML("beforeend",
        `<div class="row${r.highlight ? " hl" : ""}"><div class="meta"><span class="lbl">${kit.esc(r.label)}</span><span class="pct num"></span></div>` +
        `<div class="bar"><div class="fill" data-pct="${r.pct}"></div></div></div>`);
    });
  },
  animate(tl, el, beat, kit) {
    const t0 = beat.sync_time;
    tl.fromTo(el.querySelector(".title"), { opacity: 0, y: 20 }, { opacity: 1, y: 0, duration: 0.35 }, beat.start + 0.05);
    el.querySelectorAll(".row").forEach((row, i) => {
      const r = beat.props.rows[i];
      const t = t0 + i * 0.4;
      tl.fromTo(row, { opacity: 0, x: -30 }, { opacity: 1, x: 0, duration: 0.3, ease: "power2.out" }, t);
      tl.fromTo(row.querySelector(".fill"), { width: "0%" }, { width: r.pct + "%", duration: 0.6, ease: "power2.out" }, t);
      kit.countUp(tl, row.querySelector(".pct"), 0, r.pct, t, 0.6, { suffix: "%", decimals: Number.isInteger(r.pct) ? 0 : 1 });
    });
    if (beat.props.caption) tl.fromTo(el.querySelector(".cap"), { opacity: 0 }, { opacity: 1, duration: 0.3 }, t0 + beat.props.rows.length * 0.4);
  },
});
