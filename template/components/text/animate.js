ReelKit.register("text", {
  mount(el, beat, kit) {
    const p = beat.props;
    const line = el.querySelector('[data-slot="text"]');
    const shade = el.querySelector(".shade");
    if (window.ReelMarks) ReelMarks.mount(el, beat, kit);   // graphics on spoken words (runtime/marks.js)
    if (!p.text) { line.remove(); shade.remove(); return; }   // clean shot: footage (and any marks) only
    const italic = p.italic_word, gold = !italic && p.gold_word;
    if (p.build && beat.build_times) {
      // One span per word (the same split as timeline.mjs buildTimes), so each can appear when it is said.
      const t = String(p.text), em = italic || gold;
      const at = em ? t.toLowerCase().indexOf(String(em).toLowerCase()) : -1;
      line.innerHTML = t.split(/(\s+)/).reduce((acc, tok) => {
        const i = acc.i; acc.i += tok.length;
        if (!tok || /^\s+$/.test(tok)) { acc.html += tok; return acc; }
        const inside = at >= 0 && i < at + em.length && i + tok.length > at;
        acc.html += `<span class="w${inside ? (italic ? " accent" : " gold") : ""}">${kit.esc(tok)}</span>`;
        return acc;
      }, { i: 0, html: "" }).html;
    } else {
      line.innerHTML = gold ? kit.emphasize(p.text, gold, "gold") : kit.emphasize(p.text, italic, "accent");
    }
    if (p.small) line.classList.add("small");
    if (p.position === "lower" || p.position === "top") line.classList.add(p.position);
    if (p.shade && p.shade !== "full") shade.classList.add(p.shade);
  },
  animate(tl, el, beat, kit) {
    const line = el.querySelector(".line");
    if (window.ReelMarks) ReelMarks.animate(tl, el, beat, kit, { headline: line });
    if (!line) return;
    const words = line.querySelectorAll(".w");
    if (words.length && beat.build_times) {
      words.forEach((w, i) => tl.fromTo(w, { opacity: 0, y: 14 }, { opacity: 1, y: 0, duration: 0.22, ease: "power2.out" }, beat.build_times[i]));
    } else {
      tl.fromTo(line, { opacity: 0, y: 24 }, { opacity: 1, y: 0, duration: 0.4, ease: "power2.out" }, beat.sync_time);
    }
  },
});
