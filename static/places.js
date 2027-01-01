/* The large picture of each place of the valley: a tap on a place opens it.
 *
 * drawPlace(key, level) gives the SVG of one place in a 360 x 440 box. The
 * levels add parts, as in the small picture (#valley in index.html), and the
 * symbols "valley-", "thing-" and "animal-" of that picture are used here too.
 * Colours come only from the classes of style.css, so the dark theme and the night work. */
(() => {
  "use strict";

  const path = (cls, d) => `<path class="${cls}" d="${d}"/>`;
  /* A line in the colour of `cls`, `w` wide. */
  const line = (cls, d, w) => `<path class="${cls}" style="stroke-width:${w}" d="${d}"/>`;
  const rect = (cls, x, y, w, h, r = 0) => `<rect class="${cls}" x="${x}" y="${y}" width="${w}" height="${h}" rx="${r}"/>`;
  const dot = (cls, x, y, r) => `<circle class="${cls}" cx="${x}" cy="${y}" r="${r}"/>`;
  const oval = (cls, x, y, rx, ry) => `<ellipse class="${cls}" cx="${x}" cy="${y}" rx="${rx}" ry="${ry}"/>`;
  const use = (id, x, y, w, h = w) => `<use href="#${id}" x="${x}" y="${y}" width="${w}" height="${h}"/>`;
  /* One of the slow movements of the valley (.move-* in style.css). */
  const move = (name, art, { at, n = 0 } = {}) => `<g class="valley-move move-${name}" style="--n:${n}${at ? `;transform-origin:${at[0]}px ${at[1]}px` : ""}">${art}</g>`;
  const each = (list, draw) => list.map(draw).join("");

  const cloud = (x, y, s) => `<path class="island-cloud" transform="translate(${x} ${y}) scale(${s})" d="M10 26a9 9 0 0 1 2-18 14 14 0 0 1 27-3 11 11 0 0 1 9 21Z"/>`;
  const tree = (x, foot, h) => use("valley-tree", x - h * 0.357, foot - h, h * 0.714, h);
  const sign = (x, foot) => use("valley-sign", x - 30, foot - 65, 60, 65);
  const tuft = (x, y) => path("island-grass", `M${x - 8} ${y}q-1-9-5-12 7 2 9 8 0-8 4-13 3 6 3 13 3-6 9-8-5 4-5 12Z`);
  const flower = (x, y, cls = "island-flower") => `${line("valley-reed", `M${x} ${y}v-12`, 2)}${each([[-4, 0], [4, 0], [0, -4], [0, 4]], ([dx, dy]) => dot(cls, x + dx, y - 15 + dy, 3.6))}${dot("island-flower-center", x, y - 15, 2.8)}`;
  const gull = (x, y, s = 1) => `<path class="island-bird" transform="translate(${x} ${y}) scale(${s})" d="M0 0q6-7 11 0 5-7 11 0"/>`;

  /* A drawing that shows only after dusk. */
  const night = (id, x, y, w, h = w, n = 0) => `<use class="night-only" href="#${id}" style="--n:${n}" x="${x}" y="${y}" width="${w}" height="${h}"/>`;
  const FLIES = [[30, 236], [92, 300], [168, 250], [236, 346], [300, 262], [326, 372], [58, 388]];

  const sky = (moonX, moonY) => [
    '<rect class="island-sky" width="360" height="440"/>',
    path("island-sky-low", "M0 90Q180 60 360 90V240H0Z"),
    `<g class="scene-sun" style="--mid:180px;--reach:145px;--low:160px;--rise:104px">${dot("island-sun-halo", 0, 0, 34)}${dot("island-sun", 0, 0, 22)}</g>`,
    night("night-sky", 0, 0, 360, 200), night("night-moon", moonX - 42, moonY - 42, 84), '<use class="sky-clouds" href="#sky-clouds" x="-8" y="-6" width="376" height="78"/>',
  ].join("");

  /* ---- the lookout ------------------------------------------------------- */

  /* The path goes up the hill and gets narrow at the top. */
  const trailX = (y) => 158 - (8 + ((y - 140) / 290) * 36) * Math.sin(((430 - y) / 290) * Math.PI * 2.5);
  const trailW = (y) => 5 + ((y - 140) / 290) * 13;
  function trail() {
    const ys = [...Array(30).keys()].map((i) => 140 + i * 10);
    const side = (sign_, list) => list.map((y) => `${(trailX(y) + sign_ * trailW(y)).toFixed(1)} ${y}`).join("L");
    return path("island-sand", `M${side(-1, ys)}L${side(1, ys.toReversed())}Z`);
  }

  const lookout = (level) => [
    sky(300, 58), cloud(18, 40, 1.3), cloud(214, 100, 0.9),
    path("island-hill-far", "M0 250Q60 150 130 200T270 170 360 210V300H0Z"),
    path("island-ground-shade", "M232 440C250 270 286 190 338 186S410 230 420 440Z"), path("island-ground-light", "M254 440C268 290 300 206 340 204S400 260 404 440Z"),
    path("island-ground-shade", "M-40 440C10 260 80 130 160 122S290 250 350 440Z"), path("island-ground-light", "M-10 440C40 280 100 150 160 138S250 270 300 440Z"),
    path("island-ground", "M0 388Q120 356 240 376T360 372V440H0Z"),
    level === 0 && sign(170, 400),
    level >= 1 && trail(),
    level >= 1 && `${rect("island-trunk-shade", 58, 320, 7, 62, 2)}${path("island-trunk", "M40 326h44l10 9-10 9H40Z")}${path("island-trunk", "M84 350H46l-10 8 10 8h38Z")}${path("valley-leaf", "M62 341v-9q-7 0-7-6 7 0 7 6 0-6 7-6 0 6-7 6Z")}`,
    level >= 1 && each([[24, 408], [92, 420], [286, 404], [336, 420]], ([x, y], i) => flower(x, y, i % 2 ? "shop-gold" : "island-flower")),
    level >= 2 && each([404, 374, 346, 320, 296, 272, 250, 229, 209, 190, 172, 156], (y) => {
      const [x, w] = [trailX(y), trailW(y) + 4];
      return `${rect("island-rock", x - w, y, w * 2, w * 0.42, 2)}${rect("island-rock-light", x - w, y, w * 2, w * 0.22, 2)}`;
    }),
    level >= 2 && `${each([[250, 372, 18, 8], [250, 361, 13, 6.5], [251, 352, 9, 5.5], [250, 345, 5, 4]], ([x, y, rx, ry], i) => oval(i % 2 ? "island-rock-light" : "island-rock", x, y, rx, ry))}`,
    level >= 3 && move("bridge", [
      line("valley-plank", "M212 152Q262 204 322 192", 10), line("valley-log", "M226 160l-5 10M240 171l-5 10M255 181l-3 10M271 187l-1 11M287 190v11M303 190v11", 2),
      line("valley-rope", "M212 126Q262 178 322 166M212 124v32M238 148v28M266 162v28M294 166v28M322 164v32", 2.6),
      each([[222, 137], [236, 149], [251, 158], [267, 164], [283, 167], [299, 168]], ([x, y], i) => path(["shop-red", "shop-gold", "shop-blue"][i % 3], `M${x} ${y}l12 4-8 11Z`)),
    ].join("")),
    level >= 4 && `<g transform="translate(0 12)">${[
      line("valley-beam", "M134 136 142 66M186 136 178 66M137 112 181 88M183 112 139 88", 5),
      rect("island-trunk-shade", 138, 30, 44, 30), rect("valley-glass", 145, 35, 30, 16, 2), rect("island-trunk", 126, 58, 68, 9, 2),
      line("valley-rope", "M128 58V46M192 58V46M128 47h10M182 47h10", 2.4), path("valley-roof", "M126 33 160 10 194 33Z"),
      line("valley-rope", "M160 12V-4", 2), move("kite", path("shop-gold", "M160-4q9-4 17 1t15 0v10q-8 5-15 0t-17 0Z"), { at: [160, 0] }),
      gull(70, 92, 0.9), gull(96, 78, 0.7),
    ].join("")}</g>`,
  ];

  /* ---- the kitchen garden ------------------------------------------------ */

  const bed = (x, y, w, h) => `${rect("island-trunk", x - 4, y - 3, w + 8, h + 8, 6)}${rect("valley-soil", x, y, w, h, 4)}`;
  const sprout = (x, y) => line("valley-sprout", `M${x} ${y}v-14M${x} ${y - 9}q-9 0-9-8M${x} ${y - 9}q9 0 9-8`, 4);
  const appleTree = (x, foot, h, apples) => `${tree(x, foot, h)}${each(apples, ([dx, dy]) => `${dot("shop-red", x + dx, foot - h + dy, 5.5)}${line("valley-reed", `M${x + dx} ${foot - h + dy - 5}v-4`, 1.8)}`)}`;

  const garden = (level) => [
    sky(70, 54), cloud(230, 34, 1.4), cloud(140, 74, 0.8),
    path("island-hill-far", "M0 200Q80 130 170 170T360 150V240H0Z"),
    path("island-bush", "M0 196q14-26 34-18 14-22 38-10 18-20 40-4 20-18 40 0 22-18 42 0 20-18 42-2 20-18 42 2 22-16 40 2 24-14 42 6V250H0Z"),
    path("island-ground", "M0 206Q180 192 360 206V440H0Z"), path("island-ground-light", "M0 226Q180 212 360 226 320 250 180 246T0 226Z"),
    each([...Array(13).keys()], (i) => path("shop-cream", `M${i * 30 - 6} 214v-34l7-8 7 8v34Z`)), rect("shop-sail", 0, 186, 360, 5), rect("shop-sail", 0, 203, 360, 5),
    level === 0 && sign(160, 320),
    level >= 3 && [
      path("valley-glass", "M14 262V146L70 108 126 146V262Z"),
      each([[36, 262], [70, 262], [104, 262]], ([x, y]) => `${line("valley-reed", `M${x} ${y}v-72`, 3)}${each([-60, -42, -24], (dy, i) => `${oval("valley-leaf", x + (i % 2 ? 7 : -7), y + dy, 8, 4)}${dot("shop-red", x + (i % 2 ? -5 : 5), y + dy + 4, 4.5)}`)}`),
      line("valley-frame", "M14 262V146L70 108 126 146V262ZM14 146h112M42 262V127M98 262V127M70 108v154M14 204h112", 3.4),
      rect("island-rock", 10, 258, 120, 8, 2),
    ].join(""),
    level >= 2 && [
      line("valley-plank", "M206 262V152", 6), line("valley-plank", "M178 184h56", 6), path("shop-blue", "M188 178h36l6 46h-48Z"), path("shop-gold", "M182 180l-10-2 2 12 10 2ZM230 180l10-2-2 12-10 2Z"),
      dot("shop-tan", 206, 162, 14), dot("shop-dark", 201, 160, 2), dot("shop-dark", 211, 160, 2), line("valley-rope", "M200 167q6 5 12 0", 1.8), path("shop-tan-shade", "M184 153h44l-10-5-4-13h-16l-4 13Z"), path("shop-red", "M197 143h18l1 5h-20Z"),
      bed(136, 262, 130, 18), each([150, 176, 202, 228, 252], (x) => use("valley-carrot", x - 11, 248, 22, 19)),
    ].join(""),
    level >= 1 && `${bed(54, 312, 188, 24)}${each([74, 106, 138, 170, 202, 228], (x) => sprout(x, 328))}`,
    level >= 2 && `${bed(74, 376, 180, 30)}${each([94, 129, 164, 199, 234], (x) => use("valley-lettuce", x - 18, 366, 36, 26))}`,
    level >= 4 && `${appleTree(312, 290, 124, [[-22, 22], [4, 14], [20, 38], [-8, 48], [-28, 46]])}${appleTree(322, 386, 148, [[-26, 30], [2, 18], [24, 44], [-4, 58], [-32, 62], [16, 70]])}${each([[286, 392], [344, 396]], ([x, y]) => dot("shop-red", x, y, 5))}`,
    level >= 1 && `<g transform="translate(${level >= 4 ? "4 346" : "286 404"})">${path("shop-blue", "M0-22h30l-3 26H3Z")}${line("shop-band", "M4-22q11-16 22 0M29-8l16-12", 4)}${path("shop-blue-shade", "M41-26l10 8-5 4-9-9Z")}</g>`,
    each([[14, 428], [338, 430]], ([x, y]) => tuft(x, y)),
  ];

  /* ---- the cabin --------------------------------------------------------- */

  const pine = (x, foot, h) => `${rect("island-trunk-shade", x - 3, foot - h * 0.2, 6, h * 0.2)}${path("island-foliage-deep", `M${x} ${foot - h}l${h * 0.28} ${h * 0.42}h-${h * 0.12}l${h * 0.2} ${h * 0.42}h-${h * 0.72}l${h * 0.2}-${h * 0.42}h-${h * 0.12}Z`)}`;
  const cabinWindow = (x, lit) => `${lit ? rect("valley-glow", x - 8, 196, 54, 52, 6) : ""}${rect("island-trunk-shade", x - 3, 201, 44, 42, 2)}${rect(lit ? "valley-lit" : "valley-glass", x, 204, 38, 36)}${line("valley-log", `M${x + 19} 204v36M${x} 222h38`, 3)}`;
  const puff = (n) => `<path class="island-cloud valley-move move-smoke" style="--n:${n}" d="M240 76a8 8 0 0 1 0-16 10 10 0 0 1 18-6 10 10 0 0 1 4 22Z"/>`;

  const cabin = (level) => [
    sky(64, 50), cloud(120, 24, 1.1), cloud(286, 70, 0.9),
    path("island-hill-far", "M0 190Q70 110 150 160T360 130V250H0Z"),
    each([[16, 214, 92], [58, 208, 74], [112, 206, 84], [168, 204, 66], [222, 206, 86], [284, 206, 76], [340, 212, 96]], ([x, y, h]) => pine(x, y, h)),
    path("island-ground", "M0 206Q180 190 360 206V440H0Z"), path("island-ground-light", "M0 236Q180 216 360 236 300 262 180 258T0 236Z"),
    tree(level >= 2 ? 24 : 60, 290, 168), tree(level >= 2 ? 338 : 306, 290, 168),
    level === 0 && sign(180, 310),
    level === 1 && [
      line("valley-rope", "M64 214 100 236M302 214 264 236", 3.4),
      move("hammock", `${path("valley-cloth", "M96 232Q182 264 268 232 254 290 182 290T96 232Z")}${line("valley-cloth-line", "M116 246Q182 306 248 246M140 252Q182 286 224 252", 3)}${path("shop-cream", "M104 238q22-10 34 8-10 12-26 8Z")}`, { at: [182, 214] }),
      each([[120, 330], [236, 326]], ([x, y]) => flower(x, y, "shop-gold")),
    ].join(""),
    level === 2 && [
      line("valley-rope", "M180 140 50 306M180 140 310 306", 2.6), path("valley-roof", "M180 136 74 306H286Z"), path("island-trunk", "M180 166 104 306H256Z"), path("island-trunk-shade", "M180 214q-26 40-30 92h60q-4-52-30-92Z"), path("valley-cloth", "M180 214q-26 40-30 92h-16q10-60 46-92ZM180 214q26 40 30 92h16q-10-60-46-92Z"),
      line("valley-rope", "M36 176Q100 214 166 160M194 160Q262 214 326 176", 2),
      each([[62, 189], [92, 196], [124, 190], [236, 190], [268, 196], [298, 189]], ([x, y]) => `${dot("valley-glow", x, y + 5, 8)}${dot("valley-lit", x, y + 5, 3.6)}`),
      `${rect("island-trunk", 34, 348, 72, 18, 9)}${oval("shop-tan", 100, 357, 7, 9)}${line("valley-log", "M100 353a4 4 0 1 1-.1 0", 1.6)}`,
    ].join(""),
    level >= 3 && [
      rect("island-rock", 238, 82, 24, 54), rect("island-rock-light", 234, 78, 32, 8, 2),
      rect("island-trunk", 64, 176, 232, 120), line("valley-log", "M64 198h232M64 220h232M64 242h232M64 264h232M64 286h232", 2.4),
      path("valley-roof", "M36 184 78 104H282L324 184Z"), line("valley-rope", "M52 166H308M64 144H296M74 122H286", 1.6),
      rect("island-trunk-shade", 154, 206, 52, 90, 3), line("valley-log", "M171 208v86M188 208v86", 2), dot("shop-gold", 198, 254, 3.4),
      cabinWindow(92, level >= 4), cabinWindow(230, level >= 4),
      rect("island-trunk-shade", 52, 294, 256, 10, 2), rect("island-rock", 146, 304, 68, 8, 2), rect("island-rock-light", 138, 312, 84, 9, 2),
      each([[300, 290], [318, 290], [336, 290], [309, 276], [327, 276], [318, 262]], ([x, y]) => `${dot("island-trunk-shade", x, y, 9)}${dot("shop-tan", x, y, 6.5)}`),
    ].join(""),
    level >= 4 && [
      each([0, 1, 2], puff),
      each([92, 230], (x) => `${rect("island-trunk-shade", x - 4, 246, 46, 10, 2)}${each([4, 14, 24, 34], (dx, i) => dot(i % 2 ? "shop-pink" : "shop-gold", x + dx, 244, 4.6))}`),
      dot("shop-green", 180, 222, 11), dot("island-trunk-shade", 180, 222, 6), path("shop-red", "M180 232l-7-4v8ZM180 232l7-4v8Z"),
      each([[176, 336, 24], [190, 358, 27], [172, 384, 31], [190, 414, 36]], ([x, y, r]) => oval("island-rock-light", x, y, r, r * 0.34)),
      each([[30, 322], [326, 322]], ([x, y]) => `${rect("island-trunk-shade", x - 3, y - 48, 6, 48)}${dot("valley-glow", x, y - 56, 17)}${rect("valley-lit", x - 7, y - 64, 14, 16, 3)}${path("island-trunk-shade", `M${x - 11} ${y - 64}l11-9 11 9Z`)}`),
    ].join(""),
    each([[22, 420], [340, 416], [262, 430]], ([x, y]) => tuft(x, y)),
  ];

  /* ---- the pond ---------------------------------------------------------- */

  const reeds = (x, y, n) => move("reed", each([[0, 74], [13, 92], [26, 64]], ([dx, h]) => `${line("valley-reed", `M${x + dx} ${y}v-${h}`, 4)}${line("valley-reed-head", `M${x + dx} ${y - h + 4}v16`, 8)}`) + path("island-foliage-deep", `M${x + 6} ${y}q-20-30-22-52 20 20 28 52ZM${x + 20} ${y}q10-34 26-46-4 26-18 46Z`), { n });
  const lily = (x, y, s, bloom) => `<g transform="translate(${x} ${y}) scale(${s})">${path("island-foliage-shade", "M0 0 18-7A20 10 0 1 0 20 3Z")}${bloom ? `${each([-50, -25, 0, 25, 50], (turn) => `<ellipse class="island-flower" cx="0" cy="-9" rx="4.4" ry="10" transform="translate(-2 -2) rotate(${turn})"/>`)}${dot("island-flower-center", -2, -5, 3.4)}` : ""}</g>`;

  const pond = (level) => [
    sky(292, 56), cloud(26, 40, 1.4), cloud(168, 76, 0.8),
    path("island-hill-far", "M0 200Q90 120 190 166T360 150V240H0Z"),
    path("island-ground", "M0 196Q180 178 360 196V440H0Z"),
    each([[16, 204, 30], [62, 200, 24], [300, 200, 26], [344, 204, 32]], ([x, y, r]) => `${dot("island-bush-shade", x, y, r)}${dot("island-bush", x - 4, y - 5, r * 0.78)}`),
    tree(118, 216, 84), tree(246, 214, 72),
    path("island-ground-light", "M0 226Q180 204 360 226 340 240 180 234T0 226Z"),
    level === 0 && sign(180, 330),
    level >= 1 && [
      oval("island-sand", 196, 298, 168, 80), oval("island-sea-deep", 196, 296, 156, 71), oval("island-sea", 196, 301, 148, 62),
      move("drift", line("island-wave", "M104 276q8-6 16 0t16 0M210 262q8-6 16 0t16 0M150 330q8-6 16 0t16 0M262 312q8-6 16 0t16 0", 3)),
      each([[42, 334, 13], [60, 350, 10], [330, 342, 14], [312, 356, 9]], ([x, y, r]) => `${oval("island-rock", x, y, r, r * 0.66)}${oval("island-rock-light", x - 2, y - 2, r * 0.66, r * 0.36)}`),
      move("drift", each([[140, 300], [156, 308]], ([x, y]) => path("shop-coral", `M${x} ${y}q9-7 18 0l7-5v10l-7-5q-9 7-18 0Z`)), { n: 2 }),
    ].join(""),
    level >= 2 && `${reeds(46, 290, 0)}${reeds(300, 262, 1)}${level >= 3 ? "" : reeds(326, 318, 2)}${each([[76, 372], [26, 388]], ([x, y]) => flower(x, y))}`,
    level >= 3 && [
      lily(196, 276, 1, true), lily(238, 284, 0.8, false), lily(106, 316, 0.9, false), lily(286, 290, 0.9, true), lily(168, 262, 0.7, false),
      move("balloon", `<g transform="translate(220 242)">${each([[-9, -5, 24], [9, -5, -24], [-8, 4, -18], [8, 4, 18]], ([x, y, turn]) => `<ellipse class="valley-glass" cx="${x}" cy="${y}" rx="10" ry="3.6" transform="rotate(${turn})"/>`)}${line("shop-band", "M0-8v24", 4)}${dot("shop-blue", 0, -10, 4)}</g>`, { n: 1 }),
    ].join(""),
    level >= 4 && [
      each([[228, 318], [284, 318], [222, 352], [290, 352]], ([x, y]) => rect("island-trunk-shade", x, y, 8, 36)),
      path("island-trunk", "M232 306h54l12 90H220Z"), line("valley-log", "M231 318h57M229 331h61M228 345h64M226 360h67M224 377h71", 2.2),
      `<g transform="translate(126 256)">${move("boat", `${path("valley-roof", "M-34 0H34Q28 20 14 20H-14Q-28 20-34 0Z")}${path("island-trunk-shade", "M-34 0H34v5H-34Z")}${line("valley-plank", "M-6-10 24 12", 3)}`, { at: [0, 16] })}</g>`,
    ].join(""),
    each([[18, 426], [200, 430], [346, 424]], ([x, y]) => tuft(x, y)),
  ];

  /* ---- the harbour ------------------------------------------------------- */

  const shell = (x, y) => `${path("shop-pink", `M${x - 9} ${y}q0-13 9-13t9 13l-9 4Z`)}${line("shop-stripe", `M${x} ${y + 1}v-11M${x - 4} ${y}l-2-8M${x + 4} ${y}l2-8`, 1.3)}`;
  const star = (x, y) => path("shop-coral", `M${x} ${y - 10}l3 7 8 1-6 5 2 8-7-4-7 4 2-8-6-5 8-1Z`);
  const crate = (x, y) => `${rect("shop-tan", x, y, 26, 22, 2)}${line("valley-log", `M${x} ${y + 7}h26M${x} ${y + 15}h26M${x + 4} ${y}v22M${x + 22} ${y}v22`, 1.8)}`;

  const harbour = (level) => [
    sky(188, 52), cloud(36, 60, 1.2), cloud(262, 30, 1.2),
    path("island-hill-far", "M210 176Q262 132 310 158T360 150V190H210Z"),
    rect("island-sea-deep", 0, 172, 360, 268), path("island-sea", "M0 214Q90 204 180 214T360 212V440H0Z"),
    move("drift", line("island-wave", "M30 196q7-5 14 0t14 0M232 200q7-5 14 0t14 0M226 340q9-7 18 0t18 0M300 372q9-7 18 0t18 0M120 236q7-5 14 0t14 0", 3)),
    path("island-sea-deep", "M0 330Q110 306 200 356T360 410V440H0Z"), path("island-wave", "M0 336Q110 312 200 362T360 416"),
    path("island-sand", "M0 342Q110 318 200 368T360 422V440H0Z"),
    level === 0 && sign(70, 400),
    level >= 4 && [
      path("valley-glow valley-move move-beam", "M60 104 370 46V162ZM60 104-20 76V134Z"),
      path("island-rock", "M-10 250q6-34 32-34 16-16 42-4 30-4 50 38Z"), path("island-rock-light", "M14 232q10-14 24-10l-8 12ZM70 222q16-4 24 12l-14 2Z"),
      path("valley-sail", "M38 222 46 120H74L82 222Z"), path("valley-roof", "M44.400 140h31.200l1.800 22H42.600ZM41 184h38l1.800 22H39.200Z"), rect("island-trunk-shade", 54, 200, 12, 22, 5),
      rect("valley-lit", 48, 92, 24, 24), line("valley-log", "M60 92v24", 2), path("valley-roof", "M40 94 60 72 80 94Z"), rect("island-trunk-shade", 38, 114, 44, 8, 3), dot("shop-gold", 60, 70, 4),
      gull(118, 128, 1), gull(150, 110, 0.8), gull(300, 110, 0.9),
    ].join(""),
    level >= 2 && [
      each([[152, 250], [200, 250], [140, 320], [212, 320]], ([x, y]) => rect("island-trunk-shade", x, y, 9, 46)),
      path("island-trunk", "M150 234h62l16 142H128Z"), line("valley-log", "M149 248h65M147 263h68M145 279h72M143 296h76M140 315h81M137 335h87M133 356h93", 2.4),
      crate(150, 222), crate(176, 226), crate(160, 204),
    ].join(""),
    level >= 3 && [
      move("boat", [
        line("valley-beam", "M282 292V170", 5), path("valley-sail", "M288 174Q340 210 342 268H288Z"), path("valley-cloth", "M276 188 242 268H276Z"), line("valley-rope", "M282 172 236 284M282 172 346 284", 1.6),
        path("shop-gold", "M282 170l20-7-20-7Z"), path("valley-roof", "M224 282H352Q344 322 314 322H258Q232 322 224 282Z"), path("valley-sail", "M227 292H350l-3 8H231Z"), each([262, 288, 314], (x) => dot("valley-lit", x, 310, 4)),
      ].join(""), { at: [288, 322] }),
      line("island-wave", "M214 324q9-7 18 0t18 0 18 0 18 0 18 0 18 0 18 0", 3.4),
    ].join(""),
    level >= 1 && [
      rect("island-trunk-shade", 46, 330, 20, 56, 3), rect("island-trunk", 42, 322, 28, 11, 5), line("valley-rope", "M45 348q11 7 22 0M45 355q11 7 22 0M66 352q22 30 52 18", 4),
      shell(26, 412), shell(198, 420), star(112, 420), star(250, 430),
    ].join(""),
  ];

  const SCENES = { lookout, garden, cabin, pond, harbour };

  /* Where things are in each picture: the work of the fox (the keys of PLAY in
   * gardener.js), the foot of the visitor, and the things from the shop as
   * [middle, foot, size]. */
  const PLACE_SPOTS = {
    lookout: { play: { sweep: [132, 412], step: [146, 372], bubbles: [300, 190], telescope: [128, 142] }, visitor: [306, 424], things: { rainbow: [196, 250, 250], balloon: [48, 190, 84], kite: [330, 160, 54], windmill: [330, 300, 84] } },
    garden: { play: { sow: [150, 340], carrot: [150, 274], polish: [136, 258], apples: [300, 408] }, visitor: [36, 426], things: { beehive: [290, 318, 56] } },
    cabin: { play: { nap: [236, 304], toast: [300, 380], chop: [304, 352], tea: [236, 322] }, visitor: [92, 426], things: { lantern: [126, 336, 62], campfire: [284, 424, 60], snowman: [28, 372, 70], picnic: [36, 424, 60] } },
    pond: { play: { skim: [184, 388], flute: [184, 388], toyboat: [184, 380], fish: [318, 348] }, visitor: [326, 430], things: { bench: [48, 424, 78] } },
    harbour: { play: { rope: [70, 386], net: [126, 306], flag: [236, 318], signal: [236, 318] }, visitor: [304, 420], things: {} },
  };

  /* Where the fox stands for a thing, when beside its foot is not correct: a thing in
   * the sky, or the pond is there. `gap` is the distance, and -58 is on the thing. */
  const THING_STANDS = {
    kite: { place: { x: 330, y: 214, gap: -26 }, valley: { x: 218, y: 180, gap: -26 } },
    balloon: { place: { x: 128, y: 142 }, valley: { x: 130, y: 196 } },
    bench: { place: { x: 48, y: 420, gap: -58 }, valley: { x: 331, y: 223, gap: -58 } },
    picnic: { valley: { x: 285, y: 191, gap: -12 } },
    rainbow: { place: { x: 196, y: 400 }, valley: { x: 236, y: 200 } },
  };

  /* The fox is smaller at the back of the picture. */
  const foxScale = (y) => Math.max(0.52, 0.55 + ((y - 150) / 250) * 0.55);

  /* The picture of one place, without the fox and the visitor. `things` are the
   * keys of the shop things that the user put in the valley. */
  function drawPlace(key, level, things = []) {
    const art = SCENES[key](level).filter(Boolean);
    const shop = Object.entries(PLACE_SPOTS[key].things).filter(([name]) => things.includes(name));
    const draw = (list) => each(list, ([name, [x, foot, size]]) => use(`thing-${name}`, x - size / 2, foot - size, size));
    // The rainbow is behind the hills, so it comes after the sky.
    const behind = shop.filter(([name]) => name === "rainbow");
    art.splice(1, 0, draw(behind));
    return art.join("") + draw(shop.filter((thing) => !behind.includes(thing))) + each(FLIES, ([x, y], i) => night("night-fly", x, y, 26, 26, i));
  }

  const api = { drawPlace, foxScale, PLACE_SPOTS, THING_STANDS };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else globalThis.Places = api;
})();
