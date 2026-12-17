ReelKit.register("route", {
  mount(el, beat, kit) {
    const p = beat.props;
    el.querySelector('[data-slot="title"]').innerHTML = kit.emphasize(p.title || "", p.italic_word, "accent");
    const list = el.querySelector('[data-slot="stops"]');
    p.stops.forEach((s, i) => {
      // One line per stop: the name shrinks to fit the width left beside its note.
      const room = 848 - (s.note ? s.note.length * 19 + 28 : 0);
      const size = Math.max(26, Math.min(46, Math.floor(room / (s.name.length * 0.6))));
      list.insertAdjacentHTML("beforeend",
        `<div class="stop"><div class="node">${i < p.stops.length - 1 ? '<div class="link"></div>' : ""}<div class="dot"></div></div>` +
        `<div class="name" style="font-size:${size}px">${kit.esc(s.name)}</div>${s.note ? `<div class="note">${kit.esc(s.note)}</div>` : ""}</div>`);
    });
  },
  animate(tl, el, beat) {
    if (beat.props.title) tl.fromTo(el.querySelector(".title"), { opacity: 0, y: 20 }, { opacity: 1, y: 0, duration: 0.35 }, beat.start + 0.05);
    const stops = el.querySelectorAll(".stop");
    // The stop being named is the gold focus; earlier stops settle to beige.
    const paint = (stop, on, t) => {
      tl.set(stop.querySelector(".dot"), { borderColor: on ? "#FF8A4C" : "#BDB4A8", backgroundColor: on ? "#FF8A4C" : "#BDB4A8" }, t);
      tl.set(stop.querySelector(".name"), { color: on ? "#FFFFFF" : "#BDB4A8" }, t);
    };
    stops.forEach((stop, i) => {
      const t = beat.item_times[i];
      if (i > 0) {
        paint(stops[i - 1], false, t);
        tl.fromTo(stops[i - 1].querySelector(".link"), { scaleY: 0 }, { scaleY: 1, duration: 0.3, ease: "power2.out" }, t);
      }
      paint(stop, true, t);
      tl.fromTo(stop, { opacity: 0, x: -30 }, { opacity: 1, x: 0, duration: 0.3, ease: "power2.out" }, t);
    });
  },
});
