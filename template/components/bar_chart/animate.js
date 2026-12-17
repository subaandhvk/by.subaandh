ReelKit.register("bar_chart", {
  mount(el, beat, kit) {
    const p = beat.props, rows = beat.data;
    el.querySelector('[data-slot="title"]').innerHTML = kit.emphasize(p.title, p.italic_word, "accent");
    const max = Math.max(...rows.map((r) => r.value));
    const cur = p.current != null ? rows.findIndex((r) => String(r.label) === String(p.current)) : rows.length - 1;
    const plot = el.querySelector('[data-slot="plot"]');
    rows.forEach((r, i) => {
      const h = max > 0 ? (Math.max(0, r.value) / max) * 100 : 0;
      plot.insertAdjacentHTML("beforeend",
        `<div class="col${i === cur ? " cur" : ""}"><div class="bar" style="height:${h}%"></div>` +
        `<div class="val num" style="bottom:calc(${h}% + 12px)"></div><div class="lab">${kit.esc(r.label)}</div></div>`);
    });
  },
  animate(tl, el, beat, kit) {
    const t0 = beat.sync_time, f = beat.props.format;
    tl.fromTo(el.querySelector(".title"), { opacity: 0, y: 20 }, { opacity: 1, y: 0, duration: 0.35 }, beat.start + 0.05);
    el.querySelectorAll(".col").forEach((col, i) => {
      const t = t0 + i * 0.12;
      tl.fromTo(col.querySelector(".bar"), { scaleY: 0 }, { scaleY: 1, duration: 0.6, ease: "power2.out" }, t);
      const v = col.querySelector(".val");
      tl.fromTo(v, { opacity: 0 }, { opacity: 1, duration: 0.2 }, t + 0.2);
      kit.countUp(tl, v, 0, beat.data[i].value, t, 0.6, f);
    });
  },
});
