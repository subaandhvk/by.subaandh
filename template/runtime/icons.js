/* Line icons for floating tiles and head rings: 48×48, drawn with currentColor (cream by default), round joins.
 * Bundled with the runtime (no network). Use by name in reel.json: a list item's "tile", an "orbit" item.
 * Add an icon: one entry, same grid and stroke, no fills except small dots.
 */
(function () {
  "use strict";
  const svg = (body) =>
    `<svg viewBox="0 0 48 48" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">${body}</svg>`;
  const ICONS = {
    // money
    vault: svg('<rect x="6" y="7" width="36" height="32" rx="3"/><circle cx="24" cy="23" r="9"/><circle cx="24" cy="23" r="2.2"/>' +
      '<path d="M24 14v3M24 29v3M15 23h3M30 23h3M17.6 16.6l2.1 2.1M28.3 27.3l2.1 2.1M30.4 16.6l-2.1 2.1M19.7 27.3l-2.1 2.1"/>' +
      '<path d="M6 13h-2M6 33h-2M12 39v3M36 39v3"/>'),
    gold: svg('<path d="M9 38l3.5-9h11L27 38z"/><path d="M21 38l3.5-9h11L39 38z"/><path d="M15 29l3.5-9h11L33 29z"/>' +
      '<path d="M5 38h38"/><path d="M33 10l1 3 3 1-3 1-1 3-1-3-3-1 3-1z"/>'),
    bonds: svg('<rect x="7" y="8" width="34" height="26" rx="2"/><path d="M13 15h16M13 20h12M13 25h9"/>' +
      '<circle cx="33" cy="30" r="5"/><path d="M30.5 34.5L29 42l4-2.2 4 2.2-1.5-7.5"/>'),
    coins: svg('<ellipse cx="20" cy="12" rx="11" ry="4"/><path d="M9 12v6c0 2.2 4.9 4 11 4s11-1.8 11-4v-6"/>' +
      '<path d="M9 18v6c0 2.2 4.9 4 11 4"/><path d="M9 24v6c0 2.2 4.9 4 11 4"/>' +
      '<ellipse cx="31" cy="27" rx="9" ry="3.4"/><path d="M22 27v6c0 1.9 4 3.4 9 3.4s9-1.5 9-3.4v-6"/><path d="M22 33v5c0 1.9 4 3.4 9 3.4s9-1.5 9-3.4v-5"/>'),
    locked: svg('<rect x="11" y="21" width="26" height="20" rx="3"/><path d="M16 21v-6a8 8 0 0 1 16 0v6"/>' +
      '<circle cx="24" cy="30" r="2.6"/><path d="M24 32.6V36"/>'),
    stocks: svg('<path d="M6 40h36"/><path d="M8 34l9-9 7 5 12-14"/><path d="M30 16h6v6"/>' +
      '<path d="M12 40v-4M20 40v-8M28 40v-6M36 40v-12" opacity=".5"/>'),
    // a coin with a ₿-style mark (generic: no exchange or brand); the "cur" bar in laptop blinks (face_hook marks)
    coin: svg('<circle cx="24" cy="24" r="17"/><circle cx="24" cy="24" r="13" opacity=".45"/>' +
      '<path d="M20 15.5v17M20 16h6a4 4 0 0 1 0 8h-6M20 24h7a4.25 4.25 0 0 1 0 8.5h-7M22.5 13v3M22.5 32.5v2.5M26 13v3M26 32.5v2.5"/>'),
    laptop: svg('<rect x="9" y="10" width="30" height="20" rx="2"/><path d="M4 36h40l-3 3H7z"/>' +
      '<path d="M14 16l4 3-4 3" /><path class="cur" d="M21 23h7" stroke-width="2.4"/>'),
    // life: travel, sport, tracking
    globe: svg('<circle cx="24" cy="24" r="17"/><path d="M7 24h34M24 7c5 4.6 7 10.4 7 17s-2 12.4-7 17c-5-4.6-7-10.4-7-17s2-12.4 7-17z"/>' +
      '<path d="M10 15.5h28M10 32.5h28" opacity=".55"/>'),
    plane: svg('<path d="M42 10c-1.6-1.6-4.2-1.4-5.8.2L29 17.4 12 13l-3 3 13.5 8.2-6.3 6.3-5.7-.8-2.5 2.5 6.5 3.5 3.5 6.5 2.5-2.5-.8-5.7 6.3-6.3L34 36l3-3-4.4-17 7.2-7.2C41.4 14.2 43.6 11.6 42 10z"/>'),
    run: svg('<circle cx="29" cy="8.5" r="3.5"/><path d="M19 17l7-2.5 5 3.5 3 6 6 1.5"/><path d="M26 14.5l-4 11 7 5-2 10.5"/>' +
      '<path d="M22 25.5l-4 8-9 1"/><path d="M8 19h7M5 25h6" opacity=".5"/>'),
    bike: svg('<circle cx="11" cy="32" r="7.5"/><circle cx="37" cy="32" r="7.5"/><path d="M11 32l7-13h12l7 13M18 19l8 13h11M26 32l-2-17h-5M29 13h5"/>'),
    ski: svg('<circle cx="31" cy="8" r="3.5"/><path d="M18 18l9-3 4 7-6 6 3 9"/><path d="M27 15l-5 10 6 3"/>' +
      '<path d="M6 34l34 8M10 28l30 8" stroke-width="2.2"/>'),
    heart: svg('<path d="M24 40S7 30 7 18.5A8.5 8.5 0 0 1 24 13a8.5 8.5 0 0 1 17 5.5C41 30 24 40 24 40z"/>'),
    card: svg('<rect x="5" y="11" width="38" height="26" rx="4"/><path d="M5 18h38"/><path d="M11 30h8M23 30h4"/>'),
    calendar: svg('<rect x="7" y="10" width="34" height="31" rx="3"/><path d="M7 19h34M16 6v8M32 6v8"/>' +
      '<path d="M14 26h4M22 26h4M30 26h4M14 33h4M22 33h4"/>'),
    sheet: svg('<rect x="8" y="6" width="32" height="36" rx="3"/><path d="M8 15h32M8 24h32M8 33h32M19 6v36M29 6v36"/>' +
      '<path d="M31 37l2.5 2.5L38 34" stroke-width="2.2"/>'),
    clock: svg('<circle cx="24" cy="24" r="17"/><path d="M24 13v11l7 5"/>'),
    // AI
    chip: svg('<rect x="13" y="13" width="22" height="22" rx="3"/><rect x="19" y="19" width="10" height="10" rx="1.5"/>' +
      '<path d="M19 13V7M24 13V7M29 13V7M19 41v-6M24 41v-6M29 41v-6M13 19H7M13 24H7M13 29H7M41 19h-6M41 24h-6M41 29h-6"/>'),
    nodes: svg('<circle cx="10" cy="14" r="3"/><circle cx="10" cy="34" r="3"/><circle cx="24" cy="10" r="3"/><circle cx="24" cy="24" r="3"/>' +
      '<circle cx="24" cy="38" r="3"/><circle cx="38" cy="24" r="3"/>' +
      '<path d="M13 14.7l8 8.6M13 33.3l8-8.6M12.6 12.5L21 10.9M12.6 35.5L21 37.1M27 24h8M26.4 11.9l9.3 10M26.4 36.1l9.3-10"/>'),
    code: svg('<path d="M17 15L7 24l10 9M31 15l10 9-10 9M27 11l-6 26"/>'),
    spark: svg('<path d="M24 6l3.2 11.3L38 21l-10.8 3.7L24 36l-3.2-11.3L10 21l10.8-3.7z"/><path d="M37 33l1.2 3.6 3.8 1.4-3.8 1.4L37 43l-1.2-3.6-3.8-1.4 3.8-1.4z"/>'),
    chat: svg('<path d="M8 12a4 4 0 0 1 4-4h24a4 4 0 0 1 4 4v15a4 4 0 0 1-4 4H20l-8 7v-7a4 4 0 0 1-4-4z"/><path d="M16 18h16M16 24h10"/>'),
    brain: svg('<path d="M20 9a6 6 0 0 0-6 6 6 6 0 0 0-4 10 6 6 0 0 0 4 9 6 6 0 0 0 6 5V9z"/>' +
      '<path d="M28 9a6 6 0 0 1 6 6 6 6 0 0 1 4 10 6 6 0 0 1-4 9 6 6 0 0 1-6 5V9z"/><path d="M20 20h-4M28 20h4M20 30h-3M28 30h3"/>'),
  };
  window.ReelIcons = ICONS;
})();
