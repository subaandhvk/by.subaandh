ReelKit.register("workout", {
  mount(el, beat, kit) {
    const p = beat.props;
    el.querySelector('[data-slot="title"]').textContent = p.title || "";
    const stack = el.querySelector('[data-slot="exercises"]');
    const dots = el.querySelector('[data-slot="dots"]');
    const fit = (base, max, len) => (len > max ? Math.round((base * max) / len) : base);
    p.exercises.forEach((ex) => {
      // Sets and reps exactly as written in reel.json: "4 × 8", or just the one that is given.
      const sr = [ex.sets, ex.reps].filter((v) => v != null && v !== "").join(" × ");
      const load = ex.load != null && ex.load !== "" ? String(ex.load) : "";
      const rx = sr || load
        ? `<div class="rx">${sr ? `<span class="sr num" style="font-size:${fit(96, 9, sr.length)}px">${kit.esc(sr)}</span>` : ""}${load ? `<span class="ld">${kit.esc(load)}</span>` : ""}</div>`
        : "";
      stack.insertAdjacentHTML("beforeend", `<div class="ex"><div class="name h-bold" style="font-size:${fit(64, 22, ex.name.length)}px">${kit.esc(ex.name)}</div>${rx}</div>`);
      if (p.exercises.length > 1) dots.insertAdjacentHTML("beforeend", '<div class="dot"></div>');
    });
  },
  animate(tl, el, beat) {
    const exs = el.querySelectorAll(".ex");
    const dots = el.querySelectorAll(".dot");
    if (beat.props.title) tl.fromTo(el.querySelector(".kicker"), { opacity: 0 }, { opacity: 1, duration: 0.3 }, beat.start + 0.05);
    beat.props.exercises.forEach((_, i) => {
      const t = beat.segments[i].sync_time;
      if (i > 0) {
        tl.to(exs[i - 1], { opacity: 0, duration: 0.15 }, t);
        if (dots.length) tl.set(dots[i - 1], { backgroundColor: "#BDB4A8", opacity: 0.6 }, t);
      }
      tl.fromTo(exs[i], { opacity: 0, y: 20 }, { opacity: 1, y: 0, duration: 0.3, ease: "power2.out" }, t);
      const sr = exs[i].querySelector(".sr");
      if (sr) tl.fromTo(sr, { scale: 0.86, transformOrigin: "0% 100%" }, { scale: 1, duration: 0.4, ease: "back.out(1.6)" }, t + 0.05);
      if (dots.length) tl.set(dots[i], { backgroundColor: "#FFFFFF" }, t);
    });
  },
});
