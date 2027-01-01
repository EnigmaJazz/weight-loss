/* What the fox does because of the weather, the time of the day, and what is on
 * the island: the plants, the things from the shop and the animal of today.
 *
 * Each row is one moment, and a new moment needs only a new row:
 *   weather, time  it fits only these (a weather of sky.js, a time of `timeOf`)
 *   windy          it needs wind
 *   not            it does not fit these weathers
 *   pose, face     the arms and the face, as in style.css (data-pose, data-face)
 *   move           how the body moves (data-move in style.css)
 *   art            what the fox holds; it moves with the body. Without a `pose`, the
 *                  paw goes over it at the hand, so the thing must be there
 *   ground         what stays at its place
 * The art is in the units of gardener.js: the right hand is at 64,54, the ground
 * at 80, and the plant, the thing or the animal is on the right. */
(() => {
  "use strict";

  const WET = ["rain", "thunder", "snow"];
  const GREY = [...WET, "cloudy", "fog"]; // no sun and no stars
  const SUNNY = { weather: ["clear", "partly"], time: ["morning", "midday", "afternoon"] };

  const path = (cls, d, style = "") => `<path class="tool-${cls}"${style && ` style="${style}"`} d="${d}"/>`;
  const dot = (cls, x, y, r, n = 0) => `<circle class="${cls.split(" ").map((c) => `tool-${c}`).join(" ")}" style="--n:${n}" cx="${x}" cy="${y}" r="${r}"/>`;
  const oval = (cls, x, y, rx, ry) => `<ellipse class="tool-${cls}" cx="${x}" cy="${y}" rx="${rx}" ry="${ry}"/>`;
  const box = (cls, x, y, w, h, r = 0) => `<rect class="tool-${cls}" x="${x}" y="${y}" width="${w}" height="${h}" rx="${r}"/>`;
  const act = (name, art, n = 0, at = "") => `<g class="tool-${name}" style="--n:${n}${at && `;transform-origin:${at}`}">${art}</g>`;
  const dots = (cls, r, points) => points.map(([x, y], i) => dot(cls, x, y, r, i)).join("");
  const many = (name, points, draw) => points.map(([x, y], i) => act(name, draw(x, y), i)).join("");

  const heart = (x, y) => path("red", `M${x} ${y + 5}c-9-6-7-12-3-12q3 0 3 3 0-3 3-3c4 0 6 6-3 12Z`);
  const note = (x, y) => path("line", `M${x + 3} ${y}v-13q6 1 6 6`) + oval("flower", x, y, 4, 3);
  const star = (x, y, r = 5) => path("gold", `M${x} ${y - r}l${r * 0.3} ${r * 0.7} ${r * 0.7} ${r * 0.3}-${r * 0.7} ${r * 0.3}-${r * 0.3} ${r * 0.7}-${r * 0.3}-${r * 0.7}-${r * 0.7}-${r * 0.3} ${r * 0.7}-${r * 0.3}Z`);
  const leaf = (x, y) => path("leaf", `M${x} ${y}q7-5 13 0-6 6-13 0Z`);
  const flake = (x, y) => dot("snow", x, y, 2.6);
  const mark = (x, y) => path("line", `M${x} ${y}q0-5 4-5t4 4q0 3-4 4v3M${x + 4} ${y + 10}v.1`);
  const hearts = many("note", [[74, 28], [86, 20], [97, 28]], heart);
  const notes = many("note", [[72, 34], [84, 24], [96, 32]], note);
  const puddle = (x, rx = 20) => oval("sea", x, 81, rx, 4.5);
  const basket = path("line", "M56 64q9-19 18 0") + path("trunk", "M53 64h24l-3 13H56Z");
  const book = path("red", "M60 46h24v18H60Z") + path("cream", "M62 44h20v17H62Z") + path("line", "M72 45v15");

  const MOMENTS = {
    /* ---- rain ---- */
    umbrella: { weather: ["rain"], move: "sway", art: path("pole", "M64 58V-8") + path("red", "M24-4Q30-34 64-34T104-4Q94-11 84-4 74-11 64-4 54-11 44-4 34-11 24-4Z") },
    puddle: { weather: ["rain"], pose: "cheer", move: "jump", ground: puddle(32, 28) + dots("hop sea", 2.6, [[10, 78], [30, 80], [52, 78]]) },
    bucket: { weather: ["rain"], move: "lean", ground: dots("fall sea", 2.4, [[84, 38], [92, 32], [99, 40]]) + path("rock", "M78 60h28l-4 21H82Z") + oval("sea", 92, 61, 13, 3) },
    leafroof: { weather: ["rain"], face: "happy", art: path("pole", "M64 56Q66 22 56 0") + path("leaf", "M4-2Q20-28 58-22 88-18 98 4 72-6 54-2 28-6 4-2Z") },
    paperboat: { weather: ["rain"], move: "lean", ground: puddle(92, 22) + act("rock-boat", path("cream", "M76 70h32l-7 10H83ZM92 52l9 17H83Z"), 0, "92px 78px") },
    rainspin: { weather: ["rain"], pose: "cheer", face: "laugh", move: "spin", ground: dots("hop sea", 2.4, [[4, 78], [58, 78]]) },
    snailrace: { weather: ["rain"], pose: "cheer", move: "hop", ground: many("crawl", [[78, 80], [88, 74]], (x, y) => path("cream", `M${x - 8} ${y}h17q2-7-2-9l-2 6Z`) + dot("red", x - 1, y - 5, 5)) },

    /* ---- thunder ---- */
    blanket: { weather: ["thunder"], pose: "rest", move: "shiver", art: path("violet", "M4 80Q-4 6 32 4 68 6 60 80ZM32 20A17 16 0 1 0 32 53 17 16 0 1 0 32 20Z", "fill-rule:evenodd") },
    hidebox: { weather: ["thunder"], pose: "rest", move: "crouch", ground: path("trunk", "M4 52h56v29H4Z") + path("cream", "M28 52h8v29h-8Z") },
    countstorm: { weather: ["thunder"], pose: "think", ground: dots("note gold", 3.6, [[70, 20], [82, 14], [94, 20]]) },
    fort: { weather: ["thunder", "rain"], pose: "rest", face: "happy", ground: path("red", "M-30 81 32-40 94 81H68L32 0-4 81Z") + path("cream", "M-4 81 32 0l4 9L2 81ZM68 81 32 0l-4 9 34 72Z") + path("gold", "M32-40l14-5v10Z") },

    /* ---- snow ---- */
    snowball: { weather: ["snow"], move: "lean", ground: act("grow", dot("snow", 92, 62, 18), 0, "92px 80px") },
    flakes: { weather: ["snow"], pose: "cheer", face: "laugh", move: "hop", ground: many("fall", [[18, -8], [34, -16], [50, -6]], flake) },
    snowangel: { weather: ["snow"], pose: "cheer", face: "happy", move: "lie", ground: dots("puff snow", 3, [[-6, 76], [84, 76]]) },
    sled: { weather: ["snow"], pose: "cheer", face: "laugh", move: "slide", art: path("red", "M0 74h62q10 0 12-10l4 2q-2 14-14 14H0Z") + path("edge", "M4 84h62q10 0 14-8") },
    shovel: { weather: ["snow"], ground: path("snow", "M76 81q14-20 32 0Z") + dots("hop snow", 2.8, [[84, 70], [92, 66], [99, 70]]), art: act("stab", path("pole", "M62 46 78 66") + path("rock", "m74 70 8-9 11 9-9 9Z")) },
    cocoa: { weather: ["snow", "fog"], face: "happy", art: path("red", "M62 46h19l-2 19H64Z") + path("line", "M80 50q9 0 8 6t-9 5") + dots("snow", 2.6, [[67, 46], [72, 45], [77, 46]]) + many("note", [[67, 38], [76, 36]], (x, y) => path("edge", `M${x} ${y}q-3-4 0-7t0-7`)) },
    tinyfox: { weather: ["snow"], pose: "proud", ground: dot("snow", 92, 70, 12) + dot("snow", 92, 52, 9) + path("snow", "M84 47l1-10 6 6ZM100 47l-1-10-6 6Z") + dots("dark", 1.3, [[89, 51], [95, 51]]) + path("red", "M90 55h4l-2 3Z") },
    skate: { weather: ["snow"], pose: "wave", move: "slide", ground: oval("sea", 32, 81, 60, 5) },

    /* ---- fog and cloud ---- */
    foglamp: { weather: ["fog"], art: path("pole", "M64 54H80v4") + act("glow", dot("gold haze", 80, 68, 22)) + path("trunk", "M73 58h14v4H73ZM73 74h14v4H73Z") + box("gold", 75, 62, 10, 12) },
    listen: { weather: ["fog"], pose: "think", move: "sway", ground: many("note", [[72, 26], [82, 22], [92, 18]], (x, y) => path("line", `M${x} ${y}q6 7 0 14`)) },
    fogbell: { weather: ["fog"], art: act("tilt", path("pole", "M64 54V46") + path("gold", "M54 74q2-4 2-12 1-9 8-9t8 9q0 8 2 12Z") + dot("trunk", 64, 76, 3)) },
    cloudshapes: { weather: ["cloudy", "partly"], pose: "think", ground: many("note", [[86, 12]], (x, y) => path("snow", `M${x - 14} ${y + 8}a8 8 0 0 1 3-15 10 10 0 0 1 19-2 8 8 0 0 1 8 17Z`)) + dots("snow", 2.4, [[66, 34], [72, 26]]) },
    knit: { weather: ["cloudy", "fog"], face: "happy", art: act("blade", path("edge", "M56 44 76 62M78 42 60 62")) + path("violet", "M60 60h16v18H60Z") + path("line", "M76 72q14 10 20 4"), ground: dot("violet", 100, 74, 7) },
    paint: { weather: ["cloudy"], not: WET, ground: path("pole", "M80 82 90 26M108 82 98 26M78 66h32") + path("cream", "M76 30h36v34H76Z") + path("sea", "M78 32h32v14H78Z") + path("leaf", "M78 62q10-16 18-6t14-2v8Z"), art: act("sweep", path("pole", "M60 54 76 46") + dot("red", 77, 45, 3)) },

    /* ---- sun ---- */
    sunbathe: { ...SUNNY, pose: "nap", face: "happy", move: "lie", ground: path("red", "M-24 79H88v5H-24Z") + path("cream", "M-10 79H4v5H-10ZM24 79h14v5H24ZM58 79h14v5H58Z") },
    parasol: { ...SUNNY, face: "happy", art: path("pole", "M64 58V0") + path("gold", "M28 2Q34-24 64-24T100 2Z") + path("cream", "M50 2Q52-20 64-24 76-20 78 2Z") },
    icecream: { ...SUNNY, face: "happy", move: "sway", art: path("gold", "M60 50h12l-6 18Z") + dot("flower", 66, 46, 7) + dot("cream", 66, 37, 6) + dot("red", 66, 30, 2.4), ground: dot("fall flower", 70, 60, 1.8) },
    sprinkler: { ...SUNNY, pose: "cheer", face: "laugh", move: "jump", ground: path("edge", "M92 81V70M86 70h12") + dots("hop sea", 2.4, [[84, 66], [92, 62], [100, 66], [88, 58]]) + dots("fall sea", 2.2, [[56, 30], [70, 36]]) },
    lemonade: { ...SUNNY, pose: "thumb", ground: path("trunk", "M76 62h36v5H76ZM79 67h4v14h-4ZM105 67h4v14h-4Z") + path("gold", "M84 46h10v16H84Z") + path("edge", "M90 46l4-9") + dot("gold", 103, 57, 5) },
    handstand: { ...SUNNY, pose: "cheer", face: "laugh", move: "flip" },

    /* ---- wind ---- */
    pinwheel: { windy: true, art: path("pole", "M64 58V20") + act("spin", path("red", "M64 18V2q12 4 0 16Z") + path("gold", "M64 18h16q-4 12-16 0Z") + path("violet", "M64 18v16q-12-4 0-16Z") + path("sea", "M64 18H48q4-12 16 0Z"), 0, "64px 18px") },
    leafchase: { windy: true, pose: "cheer", move: "hop", ground: many("blow", [[60, 24], [70, 44], [54, 62], [76, 70]], leaf) },
    leanwind: { windy: true, pose: "rest", face: "shut", move: "brace", ground: many("blow", [[58, 12], [66, 36], [60, 60]], (x, y) => path("edge", `M${x} ${y}h18q6-1 5-6t-6-2`)) },
    paperplane: { windy: true, not: WET, pose: "wave", ground: act("blow", path("cream", "M62 30 96 18 80 42 76 32Z") + path("rock", "M76 32 96 18 78 37Z")) },

    /* ---- the times of the day ---- */
    stretch: { time: ["dawn", "morning"], pose: "cheer", face: "shut", move: "stretch" },
    dew: { time: ["dawn"], not: WET, move: "lean", ground: path("leaf", "M78 80q-2-26 24-30 2 24-24 30Z") + dots("fall sea", 2.4, [[92, 60], [84, 66]]), art: path("cream", "M62 52h10l-2 10h-6Z") },
    cockcrow: { time: ["dawn"], pose: "cheer", face: "laugh", ground: notes },
    starjumps: { time: ["morning"], pose: "cheer", move: "jump" },
    newspaper: { time: ["morning"], not: WET, art: path("cream", "M60 38h44v28H60Z") + path("edge", "M71 45h10M71 52h10M71 59h10M88 45h10M88 52h10") },
    brush: { time: ["morning", "night"], face: "laugh", art: act("sweep", path("sea", "M69 54 39 46l-1 4 30 8Z") + path("snow", "M39 47l2-6 8 2-2 6Z")), ground: dots("puff snow", 2, [[30, 46], [36, 50]]) },
    sandwich: { time: ["midday"], not: WET, face: "happy", art: path("gold", "M58 52h24l-4-10H62Z") + path("leaf", "M56 52h28v4H56Z") + path("red", "M58 56h24v3H58Z") + path("gold", "M57 59h26v5H57Z") },
    skiprope: { time: ["midday", "afternoon"], not: WET, pose: "cheer", move: "jump", ground: act("rope", path("line", "M4 46Q-8 88 32 88T60 46"), 0, "32px 44px") },
    hoop: { time: ["midday", "afternoon"], pose: "cheer", move: "wiggle", ground: act("hoop", `<ellipse class="tool-line" style="stroke:var(--island-plant-red)" cx="32" cy="64" rx="27" ry="6"/>`, 0, "32px 64px") },
    juggle: { time: ["afternoon"], pose: "cheer", ground: dots("bounce red", 5, [[10, 30], [32, 22], [54, 30]]) },
    football: { time: ["afternoon", "morning"], not: WET, move: "hop", ground: act("bounce", dot("snow", 88, 72, 9) + path("dark", "M88 67l5 4-2 5h-6l-2-5Z")) },
    hopscotch: { time: ["afternoon"], not: WET, pose: "cheer", move: "hop", ground: path("edge", "M-14 80H78M-10 84H74M8 80l-4 4M32 80v4M56 80l4 4") },
    photo: { time: ["sunset", "dawn"], not: GREY, art: box("dark", 58, 42, 24, 17, 3) + dot("rock", 70, 51, 6) + dot("sea", 70, 51, 3.4) + box("rock", 62, 38, 8, 5, 1), ground: act("glow", star(88, 40, 9)) },
    guitar: { time: ["sunset", "dusk"], not: WET, face: "happy", move: "sway", art: act("strum", path("trunk", "M22 60q-4 12 8 13 6 0 10-5 10 0 9-8-3-7-11-3-10-5-16 3Z") + dot("dark", 34, 64, 3.6) + path("pole", "M44 59 74 44")), ground: notes },
    byesun: { time: ["sunset"], not: GREY, pose: "wave", move: "sway", ground: act("note", heart(80, 20)) },
    fireflies: { time: ["dusk", "night"], not: WET, art: path("sea", "M60 48h16q4 4 4 9v17H56V57q0-5 4-9Z", "opacity:.55") + box("trunk", 60, 43, 16, 5, 2) + dots("glow gold", 2.6, [[64, 60], [72, 66], [70, 55]]), ground: dots("glow gold", 2.6, [[88, 30], [98, 46], [84, 14]]) },
    lamplight: { time: ["dusk"], art: path("pole", "M62 58 82 24") + act("glow", dot("gold", 84, 18, 7)), ground: path("edge", "M98 81V30") + path("gold", "M91 14h14l-3 16H94Z") + path("trunk", "M89 14 98 5l9 9Z") },
    bedstory: { time: ["dusk", "night"], face: "happy", art: book, ground: many("note", [[86, 34], [98, 24]], star) },
    countstars: { time: ["night"], not: GREY, pose: "think", ground: many("glow", [[68, 8], [82, -4], [96, 10], [108, -6]], star) },
    wish: { time: ["night"], not: GREY, pose: "rest", face: "shut", ground: act("blow", star(64, -4, 9) + path("edge", "M56-8-44-10M56-12-26-9")) },
    stargaze: { time: ["night"], not: GREY, move: "lean", ground: path("edge", "M92 54 82 81M92 54l10 27") + path("violet", "M70 50 104 22l9 10-36 27Z") + path("gold", "M102 20l6-5 12 13-6 5Z") },
    nightcap: { time: ["night"], face: "shut", move: "sway", art: path("violet", "M14 20Q20-6 44-4q18 4 22 24-8-12-16-10 2 6 0 10Z") + path("cream", "M12 18h40v6H12Z") + dot("cream", 66, 22, 4) + path("red", "M62 46h17l-2 17H64Z") },
    owlsong: { time: ["night", "dusk"], pose: "cheer", ground: notes },

    /* ---- at any time ---- */
    chasetail: { face: "laugh", pose: "rest", move: "spin" },
    somersault: { not: WET, pose: "rest", face: "shut", move: "roll" },
    dance: { pose: "cheer", face: "happy", move: "dance", ground: notes },
    balloonred: { not: ["thunder"], move: "hop", art: path("line", "M64 54Q70 34 76 20") + oval("red", 78, 4, 13, 16) + path("red", "M78 19l4 5h-8Z") },
    magic: { not: ["thunder"], art: act("sweep", path("dark", "M62 53 82 34l3 3-20 19Z") + path("snow", "M80 36l5-5 3 3-5 5Z")), ground: many("note", [[86, 26], [98, 34], [94, 16]], star) },
    drum: { face: "laugh", move: "wiggle", art: path("red", "M14 58h36v17H14Z") + oval("cream", 32, 58, 18, 5) + act("blade", path("pole", "M64 50 44 57")), ground: notes },
    yoga: { pose: "proud", face: "shut", move: "stretch", ground: path("violet", "M-12 80H76v4H-12Z") },

    /* ---- the things from the shop, in the valley ---- */
    lantern: { target: "thing:lantern", art: path("pole", "M64 54 80 34") + path("cream", "M74 30h12v8H74Z"), ground: act("glow", dot("gold haze", 92, 20, 16)) + dot("gold", 92, 20, 5) },
    benchrest: { target: "thing:bench", pose: "nap", face: "happy", ground: hearts },
    kitefly: { target: "thing:kite", not: ["thunder"], face: "laugh", move: "brace" },
    balloonwave: { target: "thing:balloon", pose: "wave", move: "hop" },
    marshmallow: { target: "thing:campfire", face: "happy", art: path("pole", "M62 56 98 50") + box("snow", 92, 44, 12, 10, 3) },
    picnicbite: { target: "thing:picnic", face: "happy", art: dot("red", 68, 50, 7) + path("leaf", "M68 43q2-7 8-6-1 6-8 6Z"), ground: dots("hop gold", 1.8, [[64, 60], [72, 60]]) },
    millblow: { target: "thing:windmill", pose: "proud", face: "laugh", move: "stretch", ground: many("blow", [[52, 36], [56, 46], [52, 56]], (x, y) => path("edge", `M${x} ${y}h16`)) },
    honey: { target: "thing:beehive", art: path("gold", "M58 48h16q3 3 3 8v14H55V56q0-5 3-8Z") + box("cream", 57, 43, 18, 6, 2) + path("cream", "M58 56h16v8H58Z"), ground: many("bounce", [[84, 30], [96, 20]], (x, y) => oval("gold", x, y, 5, 3.6) + path("dark", `M${x - 1} ${y - 3.5}h2.4v7h-2.4Z`) + oval("snow", x, y - 5, 2.6, 3)) },
    snowmanhat: { target: "thing:snowman", pose: "wave", face: "laugh", ground: many("fall", [[74, 20], [88, 12], [100, 22]], flake) },
    rainbowcheer: { target: "thing:rainbow", pose: "cheer", face: "happy", move: "dance", ground: many("note", [[70, 22], [84, 12]], star) },

    /* ---- the animal of today ---- */
    deerapple: { target: "animal:deer", art: dot("red", 70, 50, 7) + path("leaf", "M70 43q2-7 8-6-1 6-8 6Z"), ground: act("note", heart(92, 16)) },
    butterflydance: { target: "animal:butterfly", pose: "cheer", face: "happy", move: "dance", ground: dots("glow gold", 2, [[74, 30], [84, 20]]) },
    badgerdig: { target: "animal:badger", art: act("stab", path("pole", "M58 46 70 66") + path("rock", "m66 68 7-6 7 14-10 2Z")), ground: dots("hop trunk", 2.6, [[70, 78], [78, 78]]) },
    ottershell: { target: "animal:otter", art: act("stab", path("flower", "M60 54a8 8 0 0 1 16 0l-8 8Z")), ground: dots("hop sea", 2.4, [[74, 44], [84, 30]]) },
    crabclap: { target: "animal:crab", pose: "cheer", face: "laugh", move: "slide", ground: many("note", [[78, 26], [92, 18]], star) },
    sheepbrush: { target: "animal:sheep", art: act("sweep", path("trunk", "M62 50h20v6H62Z") + path("edge", "M66 58v4M71 58v4M76 58v4")), ground: dots("puff snow", 3, [[86, 36], [96, 30]]) },
    snailwalk: { target: "animal:snail", pose: "wave", move: "slow", ground: act("note", heart(92, 30)) },
    bathang: { target: "animal:bat", pose: "rest", face: "laugh", move: "flip" },
    swanbow: { target: "animal:swan", pose: "proud", face: "shut", move: "bow", ground: act("note", heart(90, 14)) },
    octojuggle: { target: "animal:octopus", pose: "cheer", ground: dots("bounce gold", 4.6, [[12, 28], [54, 28], [80, 16], [98, 10], [116, 16]]) },
    harerace: { target: "animal:hare", pose: "cheer", face: "laugh", move: "jump" },
    kestrelwings: { target: "animal:kestrel", pose: "cheer", move: "glide", ground: many("blow", [[46, 8], [50, 22]], (x, y) => path("edge", `M${x} ${y}h14`)) },
    robinsong: { target: "animal:robin", pose: "cheer", ground: notes },
    hedgehogball: { target: "animal:hedgehog", pose: "rest", face: "shut", move: "roll" },
    squirrelnut: { target: "animal:squirrel", art: path("gold", "M62 50h14q0 11-7 14-7-3-7-14Z") + path("trunk", "M60 50q9-9 18 0Z"), ground: dots("hop trunk", 3, [[78, 76], [88, 78]]) },
    owlhoot: { target: "animal:owl", face: "happy", art: book, ground: many("note", [[88, 14], [102, 10]], mark) },
    frogleap: { target: "animal:frog", pose: "cheer", move: "jump", ground: dots("hop sea", 2.6, [[16, 80], [48, 80]]) },
    duckbread: { target: "animal:duck", art: path("gold", "M58 54q0-9 10-9t10 9v8H58Z"), ground: dots("hop cream", 2.2, [[74, 58], [80, 62], [78, 52]]) },
    puffinfish: { target: "animal:puffin", art: act("tilt", path("sea", "M60 56q9-9 20 0l7-5v11l-7-5q-11 9-20-1Z") + dot("dark", 65, 55, 1.2)) },
    sealball: { target: "animal:seal", pose: "cheer", face: "laugh", ground: act("toss", dot("red", 66, 12, 8) + path("cream", "M59 9q7-5 14 0l1 4q-8-5-16 0Z")) },

    /* ---- the plants that the user earned, on the island ---- */
    cactushug: { target: "plant:getting_started", pose: "rest", face: "wink", move: "bounceback", ground: many("note", [[72, 30], [80, 22]], star) },
    cloverluck: { target: "plant:moving_forward", pose: "thumb", ground: many("note", [[76, 26], [88, 18], [100, 26]], (x, y) => dots("leaf", 3, [[x - 3, y], [x + 3, y], [x, y - 5]])) },
    lavendersniff: { target: "plant:consistency", pose: "rest", face: "shut", move: "lean", ground: dots("puff violet", 3, [[74, 24], [84, 18], [66, 30]]) },
    dandelionblow: { target: "plant:comeback", pose: "rest", face: "happy", move: "lean", ground: many("blow", [[92, 24], [98, 34], [94, 14], [104, 22]], (x, y) => path("edge", `M${x} ${y}v7`) + dot("snow", x, y, 3)) },
    toadstooldrum: { target: "plant:explorer", face: "laugh", move: "wiggle", art: act("stab", path("pole", "M57 59 82 36")), ground: notes },
    sunflowerdance: { target: "plant:personal_best", pose: "cheer", face: "happy", move: "sway", ground: act("note", heart(90, 10)) },
    sproutpeptalk: { target: "plant:checkpoint_10", pose: "proud", face: "happy", move: "bow", ground: hearts },
    saplingribbon: { target: "plant:checkpoint_25", art: path("red", "M62 50q12-8 20 2-10 8-20-2ZM82 52q10-10 20-2-8 10-20 2Z") + path("red", "M80 54l-6 14 6-2 2-12 4 12 6 2-6-14Z") },
    applepick: { target: "plant:checkpoint_50", art: basket, ground: dots("fall red", 4, [[74, 30], [82, 24], [78, 38]]) },
    leafpile: { target: "plant:checkpoint_75", pose: "cheer", face: "laugh", move: "jump", ground: path("red", "M-4 82q10-14 24-12t30 2 18 10Z") + path("gold", "M8 82q8-10 20-8t24 8Z") + many("hop", [[4, 72], [30, 70], [54, 72]], leaf) },
    goldenstar: { target: "plant:checkpoint_100", pose: "cheer", face: "happy", move: "jump", ground: many("note", [[72, 20], [90, 6], [104, 20]], (x, y) => star(x, y, 7)) },
    berrysnack: { target: "plant:meal_7", face: "happy", art: basket + dots("sea", 3.2, [[59, 63], [65, 61], [71, 63]]), ground: dots("hop sea", 2.4, [[88, 50], [94, 54]]) },
    grapejuice: { target: "plant:meal_30", pose: "cheer", face: "laugh", move: "stomp", ground: path("trunk", "M4 62h56l-4 20H8Z") + path("gold", "M4 66h56l-1 4H5Z") + dots("hop violet", 3, [[10, 60], [30, 58], [50, 60]]) },
    pumpkinlift: { target: "plant:meal_100", face: "shut", move: "shiver", art: act("tug", path("edge", "M62 54H80")), ground: dots("fall sea", 2, [[10, 16], [54, 16]]) },
    pinegarland: { target: "plant:weekly_quests", move: "lean", art: act("sweep", path("line", "M62 54Q78 66 92 46")) + dots("glow gold", 3, [[70, 59], [80, 58], [88, 51]]) },
    tulipbouquet: { target: "plant:weekly_good_days", face: "happy", art: path("leaf", "M64 72 56 46h4l5 18 1-22h4l-1 22 7-17h4Z") + path("red", "M52 46v-9l4 4 3-5 3 5 2-3-2 10Z") + path("gold", "M63 42v-9l4 4 2-4 4 4 1-4v9Z") + path("violet", "M73 47l3-9 3 4 5-2-2 9Z") },
  };

  /* The place of the wind in the day: app.js gives km/h. */
  const WINDY_KMH = 29;

  /** True when a moment fits `now`: { weather, wind, time, targets }, where
   * `targets` is what is in the scene, for example "animal:frog". The weather is
   * "" when it is not known. */
  function fits({ weather, not, time, windy, target }, now) {
    return (!weather || weather.includes(now.weather))
      && !not?.includes(now.weather)
      && (!time || time.includes(now.time))
      && (!windy || now.wind >= WINDY_KMH)
      && (!target || now.targets.includes(target));
  }

  /** What a moment is about: an animal, a plant, a thing, the weather, the time or nothing. */
  const about = ({ target, weather, windy, time }) => target?.split(":")[0] ?? (weather || windy ? "weather" : time ? "time" : "any");

  /** Draw a moment that fits `now`. Each subject has the same chance, so 16 plants
   * do not hide one animal, and each moment comes before a repeat. `last` is null
   * when nothing fits. */
  function drawMoment(now, { last = null, done = [] } = {}, random = Math.random) {
    const pick = (list) => list[Math.floor(random() * list.length)];
    const open = Object.keys(MOMENTS).filter((name) => name !== last && fits(MOMENTS[name], now));
    const subject = pick([...new Set(open.map((name) => about(MOMENTS[name])))]);
    const mine = open.filter((name) => about(MOMENTS[name]) === subject);
    const fresh = mine.filter((name) => !done.includes(name));
    const name = pick(fresh.length ? fresh : mine) ?? null;
    const before = fresh.length ? done : done.filter((other) => !mine.includes(other));
    return { last: name, done: name ? [...before, name] : before };
  }

  const api = { MOMENTS, WINDY_KMH, fits, about, drawMoment };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else globalThis.Moments = api;
})();
