(function () {
  const LABEL_W = 300, COL_W = 104, HEAD_H = 90, ROW_H = 122;
  // SVG strokes mirror the brand tokens (brand.css): gold = the row being said, cream = ticks landing, beige = done.
  const GOLD = "#FF8A4C", CREAM = "#FAF6F0", BEIGE = "#BDB4A8";
  const TICK = `<svg viewBox="0 0 46 46"><path d="M10 24 L19 33 L36 13" stroke="${CREAM}" stroke-dasharray="40" stroke-dashoffset="40"/></svg>`;
  const bare = (s) => String(s).toLowerCase().replace(/[^\p{L}\p{N}%]+/gu, "");
  /** Start of the first spoken word matching `w` (punctuation ignored), or null. */
  const wordAt = (beat, w) => {
    if (!w) return null;
    const hit = (beat.segments || []).flatMap((s) => s.words || []).find((x) => bare(x.text) === bare(w));
    return hit ? hit.start : null;
  };

  ReelKit.register("sheet", {
    mount(el, beat, kit) {
      const p = beat.props;
      el.querySelector('[data-slot="title"]').textContent = p.title || "";
      el.querySelector('[data-slot="kicker"]').textContent = p.kicker || "";
      const card = el.querySelector('[data-slot="card"]');
      let html = "";
      p.years.forEach((y, j) => { html += `<div class="yr" style="left:${LABEL_W + j * COL_W}px">${kit.esc(y)}</div>`; });
      html += `<div class="vline" style="left:${LABEL_W}px"></div>`;
      p.rows.forEach((r, k) => {
        const top = HEAD_H + k * ROW_H;
        html += `<div class="hline" style="top:${top}px"></div>`;
        html += `<div class="lab" data-row="${k}" style="top:${top}px">${kit.esc(r.label)}</div>`;
        p.years.forEach((_, j) => { html += `<div class="cell" data-row="${k}" style="left:${LABEL_W + j * COL_W}px;top:${top}px">${TICK}</div>`; });
      });
      card.insertAdjacentHTML("beforeend", html);
    },
    animate(tl, el, beat) {
      const p = beat.props, t = beat.start;
      // The sheet draws itself: lines across, then the year headers.
      tl.fromTo(el.querySelector(".card"), { opacity: 0, y: 30 }, { opacity: 1, y: 0, duration: 0.5, ease: "power3.out" }, t);
      tl.fromTo(el.querySelectorAll(".hline"), { scaleX: 0 }, { scaleX: 1, duration: 0.5, ease: "power2.out", stagger: 0.06 }, t + 0.15);
      tl.fromTo(el.querySelectorAll(".vline"), { scaleY: 0 }, { scaleY: 1, duration: 0.5, ease: "power2.out" }, t + 0.15);
      const yrs = el.querySelectorAll(".yr");
      tl.fromTo(yrs, { opacity: 0, y: 10 }, { opacity: 1, y: 0, duration: 0.3, stagger: 0.05 }, t + 0.3);
      const titleAt = wordAt(beat, p.title_word) ?? t + 0.1;
      if (p.title) tl.fromTo(el.querySelector(".title"), { opacity: 0, y: 20 }, { opacity: 1, y: 0, duration: 0.4, ease: "power2.out" }, titleAt);

      // Each row lands on its word: the label in gold, ticks filling across the years; the row before settles to beige.
      const labs = el.querySelectorAll(".lab");
      const cells = [...el.querySelectorAll(".cell")];
      const rowPaths = (k) => cells.filter((c) => c.dataset.row === String(k)).map((c) => c.querySelector("path"));
      const settle = (k, at) => {
        tl.set(labs[k], { color: BEIGE }, at);
        tl.set(rowPaths(k), { attr: { stroke: BEIGE } }, at);
      };
      p.rows.forEach((_, k) => {
        const at = beat.item_times[k];
        if (k > 0) settle(k - 1, at);
        tl.set(labs[k], { color: GOLD }, at);
        tl.fromTo(labs[k], { opacity: 0, x: -20 }, { opacity: 1, x: 0, duration: 0.3, ease: "power2.out" }, at);
        tl.to(rowPaths(k), { attr: { "stroke-dashoffset": 0 }, duration: 0.22, ease: "power1.out", stagger: 0.07 }, at + 0.1);
      });

      // On the year: every row done, the first year in gold, a highlight sweeps to today, the kicker in Lora italic.
      const ty = wordAt(beat, p.year_word);
      if (ty != null) {
        settle(p.rows.length - 1, ty);
        tl.set(yrs[0], { color: GOLD }, ty);
        const band = el.querySelector(".band");
        tl.set(band, { x: 0 }, t);
        tl.fromTo(band, { opacity: 0 }, { opacity: 1, duration: 0.25 }, ty);
        tl.to(band, { x: (p.years.length - 1) * COL_W, duration: 1.4, ease: "power1.inOut" }, ty + 0.2);
        if (p.kicker) tl.fromTo(el.querySelector(".kicker"), { opacity: 0, y: 14 }, { opacity: 1, y: 0, duration: 0.4, ease: "power2.out" }, ty);
      }
    },
  });
})();
