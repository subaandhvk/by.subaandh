// Line chart. Optional camera ("focus"): the beat starts close on one month, the segment into it filling the chart
// (x and y scaled apart, like a broker app's auto-scaled view), and pulls back to the whole line on "pull_word".
// Falling months ("down_count" + "down_word") light up in the loss colour one after another, DOWN_STAGGER_S apart
// (the same as timeline.mjs, which puts a tick on each).
const DOWN_STAGGER_S = 0.4;
const PAD_X = 24, PAD_Y = 34;   // the camera's window: the chart area plus room for the dots

ReelKit.register("line_chart", {
  mount(el, beat, kit) {
    const p = beat.props, rows = beat.data;
    el.querySelector('[data-slot="title"]').innerHTML = kit.emphasize(p.title, p.italic_word, "accent");
    el.querySelector('[data-slot="value_label"]').textContent = p.value_label || "";
    el.querySelector('[data-slot="note"]').textContent = p.note || "";
    el.querySelector('[data-slot="tag"]').textContent = p.tag || "";
    if (p.show_value === false) el.querySelector(".endv").style.display = "none";   // the line only, no end figure
    if (p.layout === "card") {
      el.querySelector(".c-line_chart").classList.add("card-l"); el.querySelector(".endv").style.display = "none";
      // A custom card size: the chart fills the card's inside (x and y scale apart; the camera does so anyway).
      if (p.card_top != null || p.card_height != null) {
        const top = p.card_top ?? 420, hgt = p.card_height ?? 470, card = el.querySelector(".cardbg"), svg = el.querySelector('[data-slot="chart"]');
        Object.assign(card.style, { top: `${top}px`, height: `${hgt}px` });
        Object.assign(svg.style, { top: `${top + 32}px`, height: `${hgt - 64}px` });
        svg.setAttribute("preserveAspectRatio", "none");
      }
    }
    el.querySelector('[data-slot="x0"]').textContent = rows[0].date;
    el.querySelector('[data-slot="x1"]').textContent = rows[rows.length - 1].date;
    const W = 952, H = 440, vals = rows.map((r) => r.value);
    const hi = Math.max(...vals, p.milestone ? p.milestone.value : -Infinity) * 1.08;
    const lo = Math.min(0, ...vals);
    const X = (i) => (i / (rows.length - 1)) * W;
    const Y = (v) => H - ((v - lo) / (hi - lo)) * H;
    const pts = rows.map((r, i) => `${X(i).toFixed(1)},${Y(r.value).toFixed(1)}`);
    const focus = p.focus ? rows.findIndex((r) => r.date === p.focus.at) : -1;
    const cam = focus > 0;
    // Months the line falls in (index of the month-end that is lower than the one before).
    const downs = rows.map((r, i) => (i > 0 && r.value < rows[i - 1].value ? i : -1)).filter((i) => i > 0);
    const ns = cam ? ` vector-effect="non-scaling-stroke"` : "";
    let svg = `<line x1="0" y1="${H}" x2="${W}" y2="${H}" stroke="#36312B" stroke-width="3"${ns}/>`;
    if (p.milestone) {
      const my = Y(p.milestone.value).toFixed(1);
      svg += `<g class="ms" opacity="0"><line x1="0" y1="${my}" x2="${W}" y2="${my}" stroke="#BDB4A8" stroke-width="3" stroke-dasharray="12 12"${ns}/>` +
        `<text x="0" y="${my - 16}" text-anchor="start" fill="#FAF6F0" font-family="Poppins" font-weight="600" font-size="30">${kit.esc(p.milestone.label)}</text></g>`;
      const hit = rows.findIndex((r) => r.value >= p.milestone.value);
      if (hit >= 0) svg += `<circle class="msdot" cx="${X(hit)}" cy="${Y(rows[hit].value)}" r="14" fill="#171513" stroke="#FAF6F0" stroke-width="5" opacity="0" data-frac="${hit / (rows.length - 1)}"/>`;
    }
    svg += `<polyline class="ln" points="${pts.join(" ")}" fill="none" stroke="#FF8A4C" stroke-width="9" stroke-linejoin="round" stroke-linecap="round"${ns}/>`;
    // A falling month: its segment redrawn in the loss colour over the gold (hidden until it lights up).
    if (p.down_count || cam) for (const i of downs) {
      svg += `<polyline class="dn" data-i="${i}" points="${pts[i - 1]} ${pts[i]}" fill="none" style="stroke:var(--loss)" stroke-width="9" stroke-linecap="round" opacity="0"${ns}/>`;
    }
    // Dots sit outside the camera group so they keep their size; placed from data coordinates in place().
    let dots = `<circle class="end" r="13" fill="#FF8A4C" opacity="0" data-i="${rows.length - 1}"/>`;
    if (p.down_count) for (const i of downs) dots += `<circle class="dd" data-i="${i}" r="12" style="fill:var(--loss)" stroke="#171513" stroke-width="5" opacity="0"/>`;
    // A nested <svg> is the camera's window: it clips what is outside the chart area (no ids, so a copy still works). Its
    // overflow is an inline style: the component's `.c-line_chart svg { overflow: visible }` would beat the attribute.
    el.querySelector('[data-slot="chart"]').innerHTML =
      `<svg x="${-PAD_X}" y="${-PAD_Y}" width="${W + 2 * PAD_X}" height="${H + 2 * PAD_Y}" viewBox="${-PAD_X} ${-PAD_Y} ${W + 2 * PAD_X} ${H + 2 * PAD_Y}" style="overflow:${cam ? "hidden" : "visible"}">` +
      `<g class="cam">${svg}</g><g class="dots">${dots}</g></svg>`;

    // The camera: sx0 × sy0 on the window around the focus segment; place(p) eases it to the whole chart at p = 1.
    let sx0 = 1, sy0 = 1, c0x = W / 2, c0y = H / 2;
    if (cam) {
      sx0 = p.focus.zoom || 5;
      const tx0 = Math.min(0, Math.max(W - sx0 * W, W / 2 - sx0 * (X(focus - 1) + X(focus)) / 2));   // keep the window on the line
      c0x = (W / 2 - tx0) / sx0;
      const span = W / sx0, a = Math.max(0, Math.floor((c0x - span / 2) / W * (rows.length - 1))), b = Math.min(rows.length - 1, Math.ceil((c0x + span / 2) / W * (rows.length - 1)));
      const ys = rows.slice(a, b + 1).map((r) => Y(r.value));
      const yr = Math.max(...ys) - Math.min(...ys);
      sy0 = Math.max(1, Math.min(40, (0.62 * H) / Math.max(yr, 1)));
      c0y = (Math.max(...ys) + Math.min(...ys)) / 2;
      // Lit from frame 0: the falling segment the camera starts on.
      el.querySelectorAll(".dn").forEach((d) => { if (Number(d.dataset.i) === focus) d.setAttribute("opacity", "1"); });
      el.querySelectorAll(".x").forEach((x) => { x.style.opacity = "0"; });
    }
    const g = el.querySelector(".cam");
    const dotEls = [...el.querySelectorAll(".dots circle")];
    const k = (s, s0, q) => (s0 === 1 ? 1 - q : (1 / s - 1) / (1 / s0 - 1));
    const place = (q) => {
      const sx = Math.pow(sx0, 1 - q), sy = Math.pow(sy0, 1 - q);
      const cx = W / 2 + (c0x - W / 2) * k(sx, sx0, q), cy = H / 2 + (c0y - H / 2) * k(sy, sy0, q);
      const tx = W / 2 - sx * cx, ty = H / 2 - sy * cy;
      g.setAttribute("transform", `translate(${tx.toFixed(2)} ${ty.toFixed(2)}) scale(${sx.toFixed(4)} ${sy.toFixed(4)})`);
      dotEls.forEach((d) => {
        const i = Number(d.dataset.i);
        d.setAttribute("cx", (tx + sx * X(i)).toFixed(1));
        d.setAttribute("cy", (ty + sy * Y(vals[i])).toFixed(1));
      });
    };
    if (p.drawn || cam) el.querySelector(".end").setAttribute("opacity", "1");   // whole from frame 0 (and in the loop's copy)
    place(cam ? 0 : 1);
    el._place = place;
    el._focus = focus;
  },
  animate(tl, el, beat, kit) {
    // Opening beat (starts at 0): title and milestone are on frame 0 with no fade, and the line draws from frame 0.
    const p = beat.props, first = beat.start < 0.05, wt = beat.word_times || {};
    const drawn = p.drawn || el._focus > 0;
    const t = first ? beat.start : beat.sync_time, D = p.draw_s || 1.6, rows = beat.data;
    const title = el.querySelector(".title");
    if (wt.title_word != null) tl.fromTo(title, { opacity: 0, y: 20 }, { opacity: 1, y: 0, duration: 0.35, ease: "power2.out" }, wt.title_word);
    else if (first) tl.set(title, { opacity: 1, y: 0 }, 0);
    else tl.fromTo(title, { opacity: 0, y: 20 }, { opacity: 1, y: 0, duration: 0.35 }, beat.start + 0.05);
    const ln = el.querySelector(".ln"), end = el.querySelector(".end");
    if (!drawn) {
      const len = ln.getTotalLength();
      // gap longer than the line: with a gap of exactly `len`, the next dash's round cap shows as a dot at the end
      tl.fromTo(ln, { strokeDasharray: `${len} ${len + 40}`, strokeDashoffset: len }, { strokeDashoffset: 0, duration: D, ease: "power1.inOut" }, t);
      tl.fromTo(end, { opacity: 0, scale: 0.2, transformOrigin: "50% 50%" }, { opacity: 1, scale: 1, duration: 0.25 }, t + D);
    }
    if (p.show_value !== false) kit.countUp(tl, el.querySelector('[data-slot="endv"]'), rows[0].value, rows[rows.length - 1].value, t, drawn ? 0.01 : D, p.format, "power1.inOut");
    const ms = el.querySelector(".ms"), dot = el.querySelector(".msdot");
    if (ms && first) tl.set(ms, { opacity: 1 }, 0);
    else if (ms) tl.fromTo(ms, { opacity: 0 }, { opacity: 1, duration: 0.3 }, beat.start + 0.2);
    if (dot) tl.fromTo(dot, { opacity: 0 }, { opacity: 1, duration: 0.2 }, drawn ? beat.start : t + D * Number(dot.dataset.frac));

    // The camera pulls back on its word; the tag leaves as it starts, the dates come in as it lands.
    const tag = el.querySelector(".tag");
    if (first) tl.set(tag, { opacity: 1 }, 0);
    if (el._focus > 0 && wt.pull_word != null) {
      const P = p.pull_s || 1.6, o = { q: 0 };
      tl.fromTo(o, { q: 0 }, { q: 1, duration: P, ease: "power3.inOut", immediateRender: false, onUpdate: () => el._place(o.q) }, wt.pull_word);
      tl.to(tag, { opacity: 0, duration: 0.3 }, wt.pull_word);
      tl.fromTo(el.querySelectorAll(".x"), { opacity: 0 }, { opacity: 1, duration: 0.4, immediateRender: false }, wt.pull_word + P * 0.75);
    }
    // Falling months: segment and dot, one after another, from their word.
    if (wt.down_word != null) {
      const dns = [...el.querySelectorAll(".dn")], dds = [...el.querySelectorAll(".dd")];
      dds.forEach((d, j) => {
        const at = wt.down_word + j * DOWN_STAGGER_S;
        const seg = dns.find((s) => s.dataset.i === d.dataset.i);
        if (seg && Number(seg.dataset.i) !== el._focus) tl.fromTo(seg, { opacity: 0 }, { opacity: 1, duration: 0.25, immediateRender: false }, at);
        tl.fromTo(d, { opacity: 0, scale: 0.2, transformOrigin: "50% 50%" }, { opacity: 1, scale: 1, duration: 0.3, ease: "back.out(2)", immediateRender: false }, at);
      });
    }
  },
});
