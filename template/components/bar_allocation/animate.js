ReelKit.register("bar_allocation", {
  mount(el, beat, kit) {
    const p = beat.props;
    el.querySelector('[data-slot="total_label"]').textContent = p.total_label || "";
    const track = el.querySelector('[data-slot="track"]');
    const ticks = el.querySelector('[data-slot="ticks"]');
    const ro = el.querySelector('[data-slot="readout"]');
    p.slices.forEach((s, i) => {
      track.insertAdjacentHTML("beforeend", `<div class="slot" style="width:${s.pct}%"><div class="fill"></div></div>`);
      // Under-bar ticks carry the exact pct (labels don't fit thin slices); the label lives in the readout.
      ticks.insertAdjacentHTML("beforeend", `<div class="tick" style="width:${s.pct}%">${s.pct}%</div>`);
      ro.insertAdjacentHTML("beforeend", `<div class="ro"><div class="pct num"></div><div class="lbl">${kit.esc(s.label)}</div></div>`);
    });
  },
  animate(tl, el, beat, kit) {
    const fills = el.querySelectorAll(".fill");
    const ticks = el.querySelectorAll(".tick");
    const ros = el.querySelectorAll(".ro");
    beat.props.slices.forEach((s, i) => {
      const seg = beat.segments[i];
      const t = seg.sync_time;
      // Earlier slices step back to beige @60% when this one becomes current.
      if (i > 0) {
        tl.to(fills[i - 1], { backgroundColor: "#BDB4A8", opacity: 0.6, duration: 0.25 }, t);
        tl.to(ros[i - 1], { opacity: 0, duration: 0.15 }, t);
      }
      tl.fromTo(fills[i], { width: "0%" }, { width: "100%", duration: 0.6, ease: "power2.out" }, t);
      tl.fromTo(ticks[i], { opacity: 0 }, { opacity: 1, duration: 0.3 }, t + 0.2);
      tl.fromTo(ros[i], { opacity: 0, y: 20 }, { opacity: 1, y: 0, duration: 0.3, ease: "power2.out" }, t);
      const f = { suffix: "%", decimals: Number.isInteger(s.pct) ? 0 : 1 };
      kit.countUp(tl, ros[i].querySelector(".pct"), 0, s.pct, t, 0.6, f, "power2.out");
    });
  },
});
