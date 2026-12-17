(function () {
  const CX = 540, CY = 830;                                  // centre of the rings (clear of the boxed captions)
  const RADII = { 2: [230, 380], 3: [190, 298, 400] };
  const TURN_S = [20, 28, 36];                               // seconds per turn, inner → outer; directions alternate
  const GLOBE_R = 128, ARC_R = 144, MERIDIANS = 6, GLOBE_TURN_S = 9;
  const FLIGHT = 3;                                          // a flag flies out while the count rises by this much
  const bare = (s) => String(s).toLowerCase().replace(/[^\p{L}\p{N}%]+/gu, "");
  const clamp = (v) => Math.max(0, Math.min(1, v));
  const outCubic = (p) => 1 - Math.pow(1 - p, 3);
  const outBack = (p) => { const c = 1.4; return 1 + (c + 1) * Math.pow(p - 1, 3) + c * Math.pow(p - 1, 2); };
  const wordAt = (beat, w, after = -Infinity) => {
    if (!w) return null;
    const hit = (beat.segments || []).flatMap((s) => s.words || []).find((x) => x.start >= after && bare(x.text) === bare(w));
    return hit ? hit.start : null;
  };
  /** Flags per ring, inner first: as given, or split over three rings growing outward. */
  const ringSizes = (p) => {
    if (p.rings) return p.rings;
    const n = p.countries.length, a = Math.round(n * 0.29), b = Math.round(n * 0.33);
    return [a, b, n - a - b];
  };

  ReelKit.register("flag_orbit", {
    mount(el, beat, kit) {
      const p = beat.props, flags = window.ReelFlags || {};
      el.querySelector('[data-slot="kicker"]').textContent = p.kicker || "";
      el.querySelector('[data-slot="detail"]').textContent = p.detail || "";
      el.querySelector('[data-slot="label"]').textContent = p.label || "";
      const mid = el.querySelector('[data-slot="mid"]');
      mid.style.top = `${CY - 104}px`;
      const sizes = ringSizes(p), radii = RADII[sizes.length];
      // Ring tracks, the globe (outline, three parallels, meridians redrawn every frame) and the count arc.
      let svg = radii.map((r, j) => `<circle class="trk" cx="${CX}" cy="${CY}" r="${r}" stroke-width="1.5" stroke-opacity=".14"${j === 1 ? ' stroke-dasharray="4 10"' : ""}/>`).join("");
      svg += `<g class="globe" stroke-opacity=".24" stroke-width="1.5"><circle cx="${CX}" cy="${CY}" r="${GLOBE_R}"/>`;
      [-0.55, 0, 0.55].forEach((f) => {
        const dy = f * GLOBE_R, rx = Math.sqrt(GLOBE_R * GLOBE_R - dy * dy);
        svg += `<ellipse cx="${CX}" cy="${CY + dy}" rx="${rx.toFixed(1)}" ry="${(rx * 0.16).toFixed(1)}"/>`;
      });
      for (let i = 0; i < MERIDIANS; i++) svg += `<ellipse class="mer" cx="${CX}" cy="${CY}" rx="${GLOBE_R}" ry="${GLOBE_R}"/>`;
      svg += `</g><circle class="arc" cx="${CX}" cy="${CY}" r="${ARC_R}" stroke-width="3" stroke-opacity=".55" stroke-linecap="round" transform="rotate(-90 ${CX} ${CY})" stroke-dasharray="0 9999"/>`;
      el.querySelector('[data-slot="tracks"]').innerHTML = svg;
      el.querySelector('[data-slot="flags"]').innerHTML = p.countries.map((c) =>
        `<div class="fo"><div class="fh"><div class="fp"><div class="chip"><img src="${flags[c] || ""}" alt=""></div></div>` +
        `<div class="nm">${kit.esc(c)}</div></div></div>`).join("");
    },
    animate(tl, el, beat) {
      const p = beat.props, n = p.countries.length;
      const sizes = ringSizes(p), radii = RADII[sizes.length];
      const fos = [...el.querySelectorAll(".fo")], fps = fos.map((f) => f.querySelector(".fp")), nms = fos.map((f) => f.querySelector(".nm"));
      const mers = [...el.querySelectorAll(".mer")], arc = el.querySelector(".arc"), countEl = el.querySelector(".count");
      const total = parseInt(p.count, 10) || n, arcLen = 2 * Math.PI * ARC_R;
      const t0 = beat.start + 0.2, D = p.count_s || 2;
      // Which ring and slot each flag sits in (inner ring first, in the order given).
      const slot = [];
      sizes.forEach((m, j) => { for (let i = 0; i < m; i++) slot.push({ j, i, m }); });

      // Everything moving is worked out from the time alone (seek-safe): the count, each flag's flight and place on
      // its turning ring, the globe's meridians and the arc.
      const render = (t) => {
        const e = outCubic(clamp((t - t0) / D)), c = n * e;
        const cf = (n + FLIGHT) * e;                         // flights run a little ahead, so the last flag lands too
        countEl.textContent = String(Math.min(total, Math.floor((c / n) * total + 1e-6)));
        arc.setAttribute("stroke-dasharray", `${(arcLen * c / n).toFixed(1)} 9999`);
        const dt = t - beat.start;
        fos.forEach((fo, k) => {
          const { j, i, m } = slot[k];
          const a = clamp((cf - k) / FLIGHT);
          const dir = j % 2 === 0 ? 1 : -1;
          const ang = (2 * Math.PI * i) / m + (j * Math.PI) / m + dir * (2 * Math.PI * dt) / TURN_S[j] - Math.PI / 2;
          const r = radii[j] * (a > 0 ? outBack(a) : 0);
          const y = CY + r * Math.sin(ang);
          fo.style.transform = `translate(${(CX + r * Math.cos(ang)).toFixed(1)}px, ${y.toFixed(1)}px)`;
          // The name sits on the side of the flag facing the centre, so it never drops onto the captions.
          nms[k].style.top = y > CY ? "-94px" : "50px";
          fps[k].style.transform = `scale(${(0.35 + 0.65 * a).toFixed(3)})`;
          fps[k].style.opacity = a.toFixed(3);
        });
        const ph = (2 * Math.PI * dt) / GLOBE_TURN_S;
        mers.forEach((e, i) => e.setAttribute("rx", Math.abs(GLOBE_R * Math.cos(ph + (i * Math.PI) / MERIDIANS)).toFixed(1)));
      };
      render(beat.start);
      const st = { t: beat.start };
      tl.fromTo(st, { t: beat.start }, { t: beat.end, duration: beat.end - beat.start, ease: "none", immediateRender: false, onUpdate: () => render(st.t) }, beat.start);

      // The rings and the middle settle in; the detail line shows on its word.
      tl.fromTo(el.querySelector('[data-slot="tracks"]'), { opacity: 0, scale: 0.92, transformOrigin: `${CX}px ${CY}px` }, { opacity: 1, scale: 1, duration: 0.6, ease: "power3.out" }, beat.start);
      tl.fromTo(el.querySelector('[data-slot="mid"]'), { opacity: 0, y: 16 }, { opacity: 1, y: 0, duration: 0.4, ease: "power2.out" }, beat.start + 0.1);
      if (p.kicker) tl.fromTo(el.querySelector(".kicker"), { opacity: 0 }, { opacity: 1, duration: 0.4 }, beat.start + 0.1);
      if (p.detail) tl.fromTo(el.querySelector(".detail"), { opacity: 0, y: 12 }, { opacity: 1, y: 0, duration: 0.4, ease: "power2.out" }, wordAt(beat, p.detail_word) ?? t0 + D * 0.5);

      // Highlights: one country steps forward with its name; a group steps forward and the others dim.
      const idx = (name) => p.countries.indexOf(name);
      const hs = (p.highlights || []).map((h) => ({ ...h, on: wordAt(beat, h.word) })).filter((h) => h.on != null);
      hs.forEach((h, q) => {
        const next = hs[q + 1] ? hs[q + 1].on : null;
        const group = h.countries.length > 1;
        const off = wordAt(beat, h.until, h.on + 0.01) ?? next ?? (group ? beat.end : Math.min(h.on + 1.6, beat.end));
        const mine = h.countries.map(idx).filter((k) => k >= 0);
        mine.forEach((k) => {
          const fh = fos[k].querySelector(".fh");
          tl.set(fos[k], { zIndex: 5 }, h.on);
          tl.to(fh, { scale: group ? 1.15 : 1.5, duration: 0.35, ease: "back.out(1.6)" }, h.on);
          if (!group) {
            const nm = fos[k].querySelector(".nm");
            tl.fromTo(nm, { opacity: 0, y: 8 }, { opacity: 1, y: 0, duration: 0.25, ease: "power2.out", immediateRender: false }, h.on + 0.1);
            tl.to(nm, { opacity: 0, duration: 0.2 }, off - 0.1);
          }
          if (off < beat.end) { tl.to(fh, { scale: 1, duration: 0.3, ease: "power2.inOut" }, off); tl.set(fos[k], { zIndex: 0 }, off + 0.3); }
        });
        if (group) {
          const rest = fos.filter((_, k) => !mine.includes(k)).map((f) => f.querySelector(".fh"));
          tl.to(rest, { opacity: 0.28, duration: 0.35 }, h.on);
          if (off < beat.end) tl.to(rest, { opacity: 1, duration: 0.3 }, off);
        }
      });
    },
  });
})();
