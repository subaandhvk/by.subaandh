(function () {
  const W = 1080, H = 1920;
  const ROW = 84;                                             // px per list row
  const WIN_TOP = 220 + 64;                                   // --safe-top + the title band (index.html)
  const TILE_W = 196, TILE_H = 256, SIDE = 36;                // .gtile (compose.mjs)
  const NOW = { val: "#FF8A4C", lab: "#FFFFFF" }, PAST = "#BDB4A8";   // mirror --gold, --white, --beige
  const FACE = { cx: 0.5, cy: 0.45, w: 0.42, h: 0.24 };      // fallback when the build found no face

  /** "5%" → { n: 5, decimals: 0 }; anything else → null (shown as written, no count). */
  const pct = (v) => {
    const m = /^(\d+(?:\.(\d+))?)%$/.exec(String(v || "").trim());
    return m ? { n: parseFloat(m[1]), decimals: m[2] ? m[2].length : 0 } : null;
  };

  /**
   * When each item's tile comes and goes. It floats in just before the figure is said (or at the start of the line)
   * and the figure counts up while it is said. Then:
   *   pie moment (seg.pie.moment)  it stays up through the sentence and glides into the glass pie as the pie rises
   *   pie stays (seg.pie.stay)     a tile with the icon and name (the figure is in the pie); it gives way to the next
   *   no pie                       it flies into its row of the list
   */
  function tileTimes(seg, hold) {
    const enter = Math.max(seg.start, seg.sync_time - 0.35);
    const fill = Math.max(enter + 0.15, seg.sync_time);
    const pie = seg.pie || {};
    if (pie.moment) return { enter, fill, count: 0.8, glide: pie.moment.start, row: pie.moment.start };
    if (pie.stay) return { enter, fill, count: 0.8, stay: true, row: fill };
    const end = seg.start + seg.duration;
    const dock = Math.max(fill + 0.75, Math.min(fill + 0.75 + hold, end - 0.5));
    return { enter, fill, count: 0.75, dock, row: dock + 0.25 };
  }

  ReelKit.register("list", {
    mount(el, beat, kit) {
      const p = beat.props;
      const vis = p.visible || 3;
      el.style.setProperty("--row", `${ROW}px`);
      el.querySelector(".win").style.height = `${vis * ROW}px`;
      el.querySelector('[data-slot="title"]').textContent = p.title || "";
      // "rows": false: no list (the running pie shows each figure and name instead).
      if (p.rows === false) { el.querySelector(".win").style.display = "none"; el.querySelector(".title").style.display = "none"; }
      const track = el.querySelector('[data-slot="items"]');
      const tiles = el.querySelector('[data-slot="tiles"]');
      const icons = window.ReelIcons || {};
      // Labels stay on one line: long ones shrink.
      const fit = (base, max, len) => (len > max ? Math.round((base * max) / len) : base);
      const face = beat.face_box || FACE;
      let side = 0;
      p.items.forEach((it, i) => {
        track.insertAdjacentHTML("beforeend",
          `<div class="item">${it.value ? `<span class="val">${kit.esc(it.value)}</span>` : ""}` +
          `<span class="lab" style="font-size:${fit(56, 15, it.label.length)}px">${kit.esc(it.label)}</span></div>`);
        if (!it.tile) return;
        // Beside the face, eye height, alternating sides; voice only (no face): centred under the pie.
        const solo = !!beat.voice_only, g = kit.reel && kit.reel.pie && kit.reel.pie.geom;
        const x = solo ? Math.round(W / 2 - TILE_W / 2) : side++ % 2 === 0 ? SIDE : W - SIDE - TILE_W;
        const y = solo ? Math.round(g ? g.cy + g.disc + 28 : H * 0.52)
          : Math.round(Math.min(H * 0.6 - TILE_H, Math.max(H * 0.3, face.cy * H - TILE_H / 2 - 30)));
        const v = pct(it.value);
        const seg = beat.segments[i] || {};
        if (seg.pie && seg.pie.stay) {
          // The figure is in the pie's centre: the tile carries the icon and the name.
          tiles.insertAdjacentHTML("beforeend",
            `<div class="gtile big" data-i="${i}" style="left:${x}px;top:${y}px"><div class="bob"><div class="glass"></div>` +
            `<div class="ic">${icons[it.tile] || ""}</div><div class="tl" style="font-size:${fit(26, 14, it.label.length)}px">${kit.esc(it.label)}</div></div></div>`);
          return;
        }
        // With a pie the share is shown there, so the tile carries no fill (the same idea twice).
        const fill = p.pie ? "" : `<div class="fill"></div>`;
        tiles.insertAdjacentHTML("beforeend",
          `<div class="gtile" data-i="${i}" style="left:${x}px;top:${y}px"><div class="bob"><div class="glass">${fill}</div>` +
          `<div class="ic">${icons[it.tile] || ""}</div><div class="num">${kit.esc(v ? `0%` : it.value || "")}</div>` +
          `<div class="tl" style="font-size:${fit(23, 14, it.label.length)}px">${kit.esc(it.label)}</div></div></div>`);
      });
    },
    animate(tl, el, beat, kit) {
      const p = beat.props;
      const vis = p.visible || 3;
      const items = el.querySelectorAll(".item");
      const track = el.querySelector(".track");
      const tileOf = {};                                         // item index → its tile (no template selectors: lint)
      el.querySelectorAll(".gtile").forEach((t) => { tileOf[t.dataset.i] = t; });
      const pieAt = kit.pieCentre();
      if (p.title) tl.fromTo(el.querySelector(".title"), { opacity: 0 }, { opacity: 1, duration: 0.3 }, beat.start + 0.05);
      tl.set(track, { y: 0 }, beat.start);
      // A head ring in this beat: the list steps back while it circles (the top third stays calm), then returns.
      if (beat.orbit && p.rows !== false) {
        const top = [el.querySelector(".title"), el.querySelector(".win")];
        tl.to(top, { opacity: 0.18, duration: 0.4, ease: "power2.out" }, beat.orbit.from);
        tl.to(top, { opacity: 1, duration: 0.4, ease: "power2.out" }, beat.orbit.until);
      }
      const paint = (item, now, t) => {
        const val = item.querySelector(".val"), lab = item.querySelector(".lab");
        if (val) tl.set(val, { color: now ? NOW.val : PAST }, t);
        tl.set(lab, { color: now ? NOW.lab : PAST }, t);
        if (!now) tl.to(item, { opacity: 0.6, duration: 0.2 }, t);
      };
      const times = p.items.map((it, i) => (tileOf[i] ? tileTimes(beat.segments[i], it.hold != null ? it.hold : 0.6) : null));
      // While the pie stays, a tile gives way when the next one comes in (or when the pie leaves).
      const stayEnd = (beat.pie_shows || []).filter((sh) => sh.kind === "stay").map((sh) => sh.end)[0] ?? beat.end - 0.3;
      times.forEach((t, i) => {
        if (!t || !t.stay) return;
        const next = times.slice(i + 1).find(Boolean);
        t.leave = Math.min(stayEnd, next ? next.enter : stayEnd);
      });
      items.forEach((item, i) => {
        const it = p.items[i];
        const seg = beat.segments[i];
        const tile = tileOf[i];
        const t = times[i];
        let rowAt = seg.pie && seg.pie.moment ? seg.pie.moment.start : seg.sync_time;
        if (tile) {
          rowAt = t.row;
          // The previous row gives up its gold as this tile comes in: one gold on screen.
          if (i > 0) paint(items[i - 1], false, t.enter);
          tl.set(tile, { opacity: 0, x: 0, y: 0, scale: 1 }, beat.start);
          tl.fromTo(tile, { opacity: 0, y: 30, scale: 0.94 }, { opacity: 1, y: 0, scale: 1, duration: 0.6, ease: "power2.out", immediateRender: false }, t.enter);
          // A slow float while it is up.
          const until = t.glide ?? t.leave ?? t.dock;
          const bob = tile.querySelector(".bob");
          const half = 1.2, n = Math.max(1, Math.ceil((until - t.enter) / half));
          tl.fromTo(bob, { y: -5 }, { y: 5, duration: half, ease: "sine.inOut", yoyo: true, repeat: n - 1, immediateRender: false }, t.enter);
          const box = { x: parseFloat(tile.style.left) + TILE_W / 2, y: parseFloat(tile.style.top) + TILE_H / 2 };
          if (t.stay) {
            tl.to(tile, { opacity: 0, y: -14, duration: 0.4, ease: "power2.in" }, t.leave - 0.1);
          } else {
            // The figure shows when it is said and counts up (and, without a pie, the share fills from the bottom).
            const v = pct(it.value);
            const num = tile.querySelector(".num");
            tl.set(num, { opacity: 0 }, beat.start);
            tl.to(num, { opacity: 1, duration: 0.25 }, t.fill);
            const fill = tile.querySelector(".fill");
            if (fill) tl.set(fill, { height: "0%" }, beat.start);
            if (v) {
              if (fill) tl.to(fill, { height: `${Math.min(100, v.n)}%`, duration: 0.75, ease: "power2.out" }, t.fill);
              kit.countUp(tl, num, 0, v.n, t.fill, t.count, { suffix: "%", decimals: v.decimals });
            }
            if (t.glide != null && pieAt) {
              // As the pie rises in, the tile glides into its centre and melts into the glass.
              tl.to(tile, { x: pieAt.x - box.x, y: pieAt.y - box.y, scale: 0.32, duration: 0.6, ease: "power2.inOut" }, t.glide);
              tl.to(tile, { opacity: 0, duration: 0.2 }, t.glide + 0.45);
            } else {
              // It flies into its row of the list, shrinking as it goes.
              const slot = Math.min(i, vis - 1);
              const to = { x: W / 2 - box.x, y: WIN_TOP + slot * ROW + ROW / 2 - box.y };
              tl.to(tile, { x: to.x, y: to.y, scale: 0.22, opacity: 0, duration: 0.45, ease: "power2.in" }, t.dock);
            }
          }
        } else if (i > 0) {
          paint(items[i - 1], false, seg.sync_time);
        }
        if (i >= vis) tl.to(track, { y: -(i - vis + 1) * ROW, duration: 0.35, ease: "power2.out" }, rowAt);
        paint(item, true, beat.start);
        tl.set(item, { opacity: 0 }, beat.start);
        tl.fromTo(item, { opacity: 0, y: 18 }, { opacity: 1, y: 0, duration: 0.28, ease: "power2.out", immediateRender: false }, rowAt);
      });
    },
  });
})();
