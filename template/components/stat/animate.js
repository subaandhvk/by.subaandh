ReelKit.register("stat", {
  mount(el, beat, kit) {
    const p = beat.props;
    const v = el.querySelector('[data-slot="value"]');
    v.textContent = p.value;
    if (p.value.length > 6) v.style.fontSize = Math.round(210 * 6 / p.value.length) + "px";
    el.querySelector('[data-slot="label"]').innerHTML = kit.emphasize(p.label, p.italic_word, "accent");
  },
  animate(tl, el, beat) {
    const t = beat.sync_time;
    tl.fromTo(el.querySelector(".v"), { opacity: 0, scale: 0.82 }, { opacity: 1, scale: 1, duration: 0.45, ease: "back.out(1.6)" }, t);
    tl.fromTo(el.querySelector(".l"), { opacity: 0, y: 16 }, { opacity: 1, y: 0, duration: 0.35 }, t + 0.2);
  },
});
