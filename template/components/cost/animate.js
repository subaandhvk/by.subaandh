ReelKit.register("cost", {
  mount(el, beat, kit) {
    const p = beat.props;
    el.querySelector('[data-slot="label"]').textContent = p.label;
    const v = el.querySelector('[data-slot="amount"]');
    v.textContent = p.amount;
    if (p.amount.length > 6) v.style.fontSize = Math.round(220 * 6 / p.amount.length) + "px";
    const n = el.querySelector('[data-slot="note"]');
    if (p.note) n.textContent = p.note; else n.remove();
    const tot = el.querySelector(".tot");
    if (!p.total) { tot.remove(); return; }
    el.querySelector('[data-slot="total_label"]').textContent = p.total.label || "Total";
    el.querySelector('[data-slot="total"]').textContent = kit.fmt(p.total.from, p.total.format);
  },
  animate(tl, el, beat, kit) {
    const p = beat.props;
    const t = beat.sync_time;
    tl.fromTo(el.querySelector(".l"), { opacity: 0, y: 18 }, { opacity: 1, y: 0, duration: 0.3, ease: "power2.out" }, t);
    tl.fromTo(el.querySelector(".v"), { opacity: 0, scale: 0.82 }, { opacity: 1, scale: 1, duration: 0.45, ease: "back.out(1.6)" }, t + 0.1);
    const n = el.querySelector(".n");
    if (n) tl.fromTo(n, { opacity: 0, y: 14 }, { opacity: 1, y: 0, duration: 0.35, ease: "power2.out" }, t + 0.45);
    if (p.total) {
      const tot = el.querySelector(".tot");
      tl.fromTo(tot, { opacity: 0 }, { opacity: 1, duration: 0.25 }, t);
      kit.countUp(tl, el.querySelector('[data-slot="total"]'), p.total.from, p.total.to, t + 0.35, 0.7, p.total.format);
    }
  },
});
