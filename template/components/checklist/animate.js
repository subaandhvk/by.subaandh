(function () {
  const TICK = '<svg viewBox="0 0 40 40"><path stroke="#BDB4A8" d="M8 21 L17 30 L33 11"/></svg>';
  const CROSS = '<svg viewBox="0 0 40 40"><path stroke="#BDB4A8" d="M10 10 L30 30 M30 10 L10 30"/></svg>';
  const C = { gold: "#FF8A4C", white: "#FFFFFF", cream: "#FAF6F0", beige: "#BDB4A8", taupe: "#BDB4A8" };
  const pad = (n) => String(n).padStart(2, "0");

  // "card": the ledger. Every slot is numbered from the first frame (down from the last with "countdown"); a line fills its slot on its word (the newest
  // gold number and white text, earlier ones settle), its note follows on note_word. With "fix_word" every ✗ turns
  // into a ✓, one after another.
  function mountCard(el, p, beat, kit) {
    const root = el.querySelector(".c-checklist");
    root.classList.add("is-card");
    if (beat.face_under) root.classList.add("over-face");
    el.querySelector(".card .lab").textContent = p.title || "";
    const cnt = el.querySelector(".card .cnt");
    if (p.counter) cnt.innerHTML = p.items.map((_, k) => `<span>${k + 1} / ${p.items.length}</span>`).join("");
    const rows = el.querySelector(".card .rows");
    p.items.forEach((it, k) => {
      rows.insertAdjacentHTML("beforeend", `<div class="row"><div class="no">${pad(p.countdown ? p.items.length - k : k + 1)}</div><div class="body">` +
        (it.placeholder ? `<div class="ph">${kit.esc(it.placeholder)}</div>` : `<div class="rule"></div>`) +
        `<div class="t">${kit.esc(it.text)}</div>${it.note ? `<div class="n">${kit.esc(it.note)}</div>` : ""}</div>` +
        `<div class="mk"><span class="x">${CROSS}</span><span class="v">${TICK}</span></div></div>`);
    });
    const foot = el.querySelector('[data-slot="footer"]');
    if (p.footer) foot.innerHTML = kit.emphasize(p.footer, p.italic_word, "accent");
  }

  function animateCard(tl, el, beat) {
    const p = beat.props, t0 = beat.start;
    const rows = [...el.querySelectorAll(".card .row")];
    const q = (r, s) => r.querySelector(s);
    const iw = beat.item_word_times || [];
    const show = (r, k, at, now) => {
      const ok = p.items[k].ok;
      tl.set(q(r, ".x"), { autoAlpha: ok ? 0 : 1 }, t0);
      tl.set(q(r, ".v"), { autoAlpha: ok ? 1 : 0 }, t0);
      if (q(r, ".ph")) tl.set(q(r, ".ph"), { autoAlpha: 0 }, at);
      if (q(r, ".rule")) tl.set(q(r, ".rule"), { autoAlpha: 0 }, at);
      tl.set(q(r, ".no"), { opacity: 1, color: now ? C.gold : C.taupe }, at);
      tl.set(q(r, ".t"), { color: now ? C.white : C.beige }, at);
      tl.set(q(r, ".mk path"), { attr: { stroke: now ? C.cream : C.taupe } }, at);
      if (now) {
        tl.fromTo([q(r, ".t"), q(r, ".mk")], { opacity: 0, x: -24 }, { opacity: 1, x: 0, duration: 0.3, ease: "power2.out", immediateRender: false }, at);
        const n = q(r, ".n");
        if (n) tl.fromTo(n, { opacity: 0, y: 10 }, { opacity: 1, y: 0, duration: 0.3, ease: "power2.out", immediateRender: false }, Math.max(at + 0.25, (iw[k] && iw[k].note_word) || 0));
      } else tl.set([q(r, ".t"), q(r, ".mk"), q(r, ".n")].filter(Boolean), { opacity: 1, x: 0, y: 0 }, at);
    };
    const settle = (r, at) => {
      tl.set(q(r, ".no"), { color: C.taupe }, at);
      tl.set(q(r, ".t"), { color: C.beige }, at);
      tl.set(q(r, ".mk path"), { attr: { stroke: C.taupe } }, at);
    };
    const spans = [...el.querySelectorAll(".card .cnt span")];
    if (p.shown) {
      rows.forEach((r, k) => show(r, k, t0, false));
      if (spans.length) tl.set(spans[spans.length - 1], { opacity: 1 }, t0);
    } else rows.forEach((r, k) => {
      const at = beat.item_times[k];
      if (k > 0) settle(rows[k - 1], at);
      show(r, k, at, true);
      if (spans[k]) { tl.set(spans[k], { opacity: 1 }, at); if (k > 0) tl.set(spans[k - 1], { opacity: 0 }, at); }
    });
    // fix_word: each ✗ turns into a gold ✓ in turn, the one before settling to beige.
    const fix = beat.word_times && beat.word_times.fix_word;
    if (fix != null) {
      const crossed = rows.filter((_, k) => !p.items[k].ok);
      crossed.forEach((r, j) => {
        const at = fix + 0.1 + j * 0.28;
        if (j > 0) {
          const prev = crossed[j - 1];
          tl.set(q(prev, ".v path"), { attr: { stroke: C.beige } }, at);
          tl.set(q(prev, ".t"), { color: C.beige }, at);
        }
        tl.to(q(r, ".x"), { autoAlpha: 0, scale: 0.6, duration: 0.16, ease: "power1.in" }, at);
        tl.set(q(r, ".v path"), { attr: { stroke: C.gold } }, at);
        tl.fromTo(q(r, ".v"), { autoAlpha: 0, scale: 1.35 }, { autoAlpha: 1, scale: 1, duration: 0.3, ease: "back.out(2)", immediateRender: false }, at + 0.08);
        tl.set(q(r, ".t"), { color: C.white }, at);
      });
    }
    const foot = el.querySelector('[data-slot="footer"]');
    if (p.footer) {
      const at = (beat.word_times && beat.word_times.footer_word) || t0 + 0.2;
      tl.fromTo(foot, { opacity: 0, y: 20 }, { opacity: 1, y: 0, duration: 0.4, ease: "power2.out", immediateRender: false }, at);
    }
  }

  ReelKit.register("checklist", {
    mount(el, beat, kit) {
      const p = beat.props;
      if (p.card) return mountCard(el, p, beat, kit);
      el.querySelector('[data-slot="title"]').innerHTML = kit.emphasize(p.title || "", p.italic_word, "accent");
      const list = el.querySelector('[data-slot="list"]');
      p.items.forEach((it) => {
        list.insertAdjacentHTML("beforeend", `<div class="item${it.ok ? " ok" : " no"}"><div class="ic">${it.ok ? TICK : CROSS}</div><div class="tx">${kit.esc(it.text)}</div></div>`);
      });
    },
    animate(tl, el, beat) {
      if (beat.props.card) return animateCard(tl, el, beat);
      if (beat.props.title) tl.fromTo(el.querySelector(".title"), { opacity: 0, y: 20 }, { opacity: 1, y: 0, duration: 0.35 }, beat.start + 0.05);
      const items = el.querySelectorAll(".item");
      const NOW = { gold: "#FF8A4C", text: "#FFFFFF" }, PAST = { beige: "#BDB4A8", taupe: "#BDB4A8" };
      const paint = (item, on, t) => {
        const ok = item.classList.contains("ok");
        const ring = on ? NOW.gold : ok ? PAST.beige : PAST.taupe;
        tl.set(item.querySelector(".ic"), { borderColor: ring }, t);
        tl.set(item.querySelector("path"), { attr: { stroke: on ? NOW.gold : ring } }, t);
        tl.set(item.querySelector(".tx"), { color: on ? NOW.text : PAST.beige }, t);
      };
      items.forEach((item, i) => {
        const t = beat.item_times[i];
        if (i > 0) paint(items[i - 1], false, t);
        paint(item, true, t);
        tl.fromTo(item, { opacity: 0, x: -30 }, { opacity: 1, x: 0, duration: 0.3, ease: "power2.out" }, t);
      });
    },
  });
})();
