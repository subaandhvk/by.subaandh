ReelKit.register("places", {
  mount(el, beat, kit) {
    const p = beat.props;
    el.querySelector('[data-slot="kicker"]').textContent = p.kicker || "";
    const stack = el.querySelector('[data-slot="places"]');
    const dots = el.querySelector('[data-slot="dots"]');
    // Names stay on one line: long ones shrink so the stamp never climbs into the captions.
    const fit = (base, max, len) => (len > max ? Math.round((base * max) / len) : base);
    p.places.forEach((pl) => {
      const detail = pl.detail ? `<div class="detail" style="font-size:${fit(40, 36, pl.detail.length)}px">${kit.esc(pl.detail)}</div>` : "";
      stack.insertAdjacentHTML("beforeend", `<div class="pl"><div class="name h-bold" style="font-size:${fit(84, 16, pl.name.length)}px">${kit.esc(pl.name)}</div>${detail}</div>`);
      if (p.places.length > 1) dots.insertAdjacentHTML("beforeend", '<div class="dot"></div>');
    });
  },
  animate(tl, el, beat) {
    const pls = el.querySelectorAll(".pl");
    const dots = el.querySelectorAll(".dot");
    if (beat.props.kicker) tl.fromTo(el.querySelector(".kicker"), { opacity: 0 }, { opacity: 1, duration: 0.3 }, beat.start + 0.05);
    // The pin is the one gold focus; it drops in with the first place and stays.
    tl.fromTo(el.querySelector(".pin"), { opacity: 0, y: -18 }, { opacity: 1, y: 0, duration: 0.35, ease: "back.out(2)" }, beat.segments[0].sync_time);
    beat.props.places.forEach((_, i) => {
      const t = beat.segments[i].sync_time;
      if (i > 0) {
        tl.to(pls[i - 1], { opacity: 0, duration: 0.15 }, t);
        if (dots.length) tl.set(dots[i - 1], { backgroundColor: "#BDB4A8", opacity: 0.6 }, t);
      }
      tl.fromTo(pls[i], { opacity: 0, y: 20 }, { opacity: 1, y: 0, duration: 0.3, ease: "power2.out" }, t);
      if (dots.length) tl.set(dots[i], { backgroundColor: "#FFFFFF" }, t);
    });
  },
});
