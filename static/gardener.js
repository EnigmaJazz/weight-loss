/* The fox as a gardener: it walks to a plant and does one garden task there.
 * Today, the island and the valley each have a fox; app.js decides where it goes and when.
 *
 * The art is in the units of #island-fox-full-symbol (64 x 82) and is drawn for
 * the right hand, which is at 64.5,54. The plant is REACH units from the middle
 * of the fox. For a plant on the left, the whole tool is mirrored. */
(() => {
  "use strict";

  const { MOMENTS, about } = typeof module !== "undefined" && module.exports ? require("./moments.js") : globalThis.Moments;

  const REACH = 58;
  const FEET = 79;
  const TEND_MS = 2600;
  const MOMENT_MS = 4200;
  /* A moment with a thing or an animal is farther from it, so the art has room. */
  const GAP = { thing: 24, animal: 20 };

  const drops = (cls, points) => points.map(([x, y], i) => `<circle class="${cls}" style="--n:${i}" cx="${x}" cy="${y}" r="2.2"/>`).join("");

  /* What the fox says and what it holds. A new task needs only a new entry. */
  const TENDING = {
    water: {
      say: "A good drink of water!",
      art: `<g class="tool-tilt"><path class="tool-line" d="M66 48C68 38 80 38 81 48M80 58 93 48"/><rect class="tool-sea" x="63" y="47" width="19" height="16" rx="3"/><path class="tool-edge" d="M90 44l7 7"/></g>${drops("tool-fall tool-sea", [[92, 60], [97, 62], [87, 61], [94, 59]])}`,
    },
    rake: {
      say: "I rake the leaves away.",
      art: `<g class="tool-sweep"><path class="tool-pole" d="M60 36 84 76"/><path class="tool-edge" d="M75 77h18M76 77v5M81 77v5M87 77v5M92 77v5"/></g>${drops("tool-hop tool-flower", [[78, 79], [90, 79], [99, 79]])}`,
    },
    dig: {
      say: "Loose soil helps the roots.",
      art: `<g class="tool-stab"><path class="tool-pole" d="M62 48 78 66"/><path class="tool-rock" d="m74 68 8-8q9 8 9 19-10 0-17-11Z"/></g>${drops("tool-hop tool-trunk", [[84, 78], [91, 79], [98, 78]])}`,
    },
    feed: {
      say: "Some plant food, to grow strong.",
      art: `<g class="tool-tilt"><path class="tool-trunk" d="M63 46q-3 10 0 20h18q3-10 0-20Z"/><path class="tool-edge" d="M63 46h18"/><path class="tool-leaf" d="M72 62q-7-4-5-11 7 2 5 11Zm0 0q7-4 5-10-6 2-5 10Z"/></g>${drops("tool-fall tool-gold", [[88, 60], [93, 62], [84, 62], [97, 60]])}`,
    },
    prune: {
      say: "Snip, snip! Room for new leaves.",
      art: `<g><g class="tool-blade"><path class="tool-pole" d="M64 58 76 53"/><path class="tool-rock" d="M76 50 93 45 78 56Z"/></g><g class="tool-blade tool-blade-low"><path class="tool-pole" d="M64 50 76 55"/><path class="tool-rock" d="M76 58 93 62 78 51Z"/></g></g><path class="tool-fall tool-leaf" style="--n:0" d="M92 58q8-3 10 4-8 3-10-4Z"/><path class="tool-fall tool-leaf" style="--n:2" d="M86 60q7-3 9 4-7 3-9-4Z"/>`,
    },
    spray: {
      say: "A fine mist for the leaves.",
      art: `<g class="tool-stab"><path class="tool-sea" d="M62 54h12v14q0 3-3 3h-6q-3 0-3-3Z"/><path class="tool-edge" d="M65 53v-6h13M75 48l-2 6"/></g>${drops("tool-puff tool-sea", [[84, 46], [90, 41], [91, 50], [97, 46]])}`,
    },
    weed: {
      say: "Out you come, little weed!",
      art: `<g class="tool-tug"><path class="tool-edge" d="M78 80q-2 5-5 6M78 80v8M78 80q2 5 5 6"/><path class="tool-leaf" d="M78 80Q58 74 62 50 76 58 78 80Q78 60 90 58 92 74 78 80Z"/></g>${drops("tool-hop tool-trunk", [[72, 80], [85, 80]])}`,
    },
    sing: {
      say: "Plants like a song. La, la, la!",
      pose: "cheer",
      art: [[72, 38], [84, 46], [94, 36]].map(([x, y], i) => `<g class="tool-note" style="--n:${i}"><path class="tool-line" d="M${x + 3} ${y}v-13q6 1 6 6"/><ellipse class="tool-flower" cx="${x}" cy="${y}" rx="4" ry="3"/></g>`).join(""),
    },
  };

  /* What the fox does in the valley: one thing for each level of each place. `at`
   * is the spot of the work in the units of #valley. A new thing needs only a
   * new entry. */
  const PLAY = {
    sweep: { place: "lookout", level: 1, at: [86, 186], art: `<g class="tool-sweep"><path class="tool-pole" d="M60 34 82 68"/><path class="tool-gold" d="m77 69 9-6 12 15-15 5Z"/></g>${drops("tool-hop tool-rock", [[88, 79], [97, 79]])}` },
    step: { place: "lookout", level: 2, at: [72, 174], art: `<g class="tool-tilt"><path class="tool-pole" d="M62 56 84 50"/><path class="tool-rock" d="M80 40h10v20H80Z"/></g><path class="tool-rock" d="M80 75h24v6H80Z"/>${drops("tool-hop tool-gold", [[86, 74], [96, 74]])}` },
    bubbles: { place: "lookout", level: 3, at: [105, 116], art: `<path class="tool-pole" d="M64 56 74 46"/><circle class="tool-line" cx="78" cy="42" r="5"/>${drops("tool-puff tool-sea", [[86, 38], [92, 30], [95, 42], [100, 34]])}` },
    telescope: { place: "lookout", level: 4, at: [70, 82], art: `<path class="tool-edge" d="M78 54 70 80M78 54 88 80"/><g class="tool-tilt"><path class="tool-trunk" d="M54 47 78 43v10L54 54Z"/><path class="tool-gold" d="M78 41 98 38v18L78 54Z"/></g>` },
    sow: { place: "garden", level: 1, at: [102, 240], art: `<path class="tool-trunk" d="M62 46h14l2 15H60Z"/><path class="tool-leaf" d="M69 58q-6-4-4-9 6 2 4 9Zm0 0q6-4 4-9-6 2-4 9Z"/>${drops("tool-fall tool-gold", [[82, 58], [88, 60], [94, 58], [99, 61]])}` },
    carrot: { place: "garden", level: 2, at: [104, 214], art: `<g class="tool-tug"><path class="tool-leaf" d="M79 62Q60 62 61 50 76 48 79 62Q92 56 88 44 78 50 79 62Z"/><path class="tool-red" d="M71 62h16l-8 24Z"/></g>${drops("tool-hop tool-trunk", [[74, 80], [87, 80]])}` },
    polish: { place: "garden", level: 3, at: [56, 222], art: `<g class="tool-sweep"><path class="tool-cream" d="M64 42q10-4 18 2l-2 15q-9 3-17-2Z"/></g>${drops("tool-puff tool-sea", [[88, 40], [92, 52], [86, 60]])}` },
    apples: { place: "garden", level: 4, at: [160, 254], art: `<path class="tool-line" d="M55 66q11-23 22 0"/><path class="tool-trunk" d="M52 66h28l-4 15H56Z"/>${drops("tool-fall tool-red", [[74, 42], [82, 36], [78, 48]])}` },
    nap: { place: "cabin", level: 1, at: [319, 164], pose: "nap", art: [[66, 24, 9], [78, 12, 12], [92, -4, 15]].map(([x, y, w], i) => `<path class="tool-note tool-line" style="--n:${i}" d="M${x} ${y}h${w}l-${w} ${w}h${w}"/>`).join("") },
    toast: { place: "cabin", level: 2, at: [284, 178], art: `<path class="tool-trunk" d="M80 77h28v4H80Z"/><g class="tool-stab"><path class="tool-red" d="M94 56q12 12 8 21H86q-4-9 8-21Z"/><path class="tool-gold" d="M94 64q7 7 5 13H89q-2-6 5-13Z"/></g><path class="tool-pole" d="M62 54 88 48"/><rect class="tool-cream" x="86" y="42" width="11" height="10" rx="3"/>` },
    chop: { place: "cabin", level: 3, at: [300, 178], art: `<path class="tool-trunk" d="M82 68h22v13H82Z"/><g class="tool-tilt"><path class="tool-pole" d="M60 58 86 44"/><path class="tool-rock" d="m80 40 9-5 9 17-10 3Z"/></g>${drops("tool-hop tool-gold", [[90, 67], [98, 67]])}` },
    tea: { place: "cabin", level: 4, at: [319, 172], art: `<path class="tool-line" d="M80 50q9 0 8 6t-9 5"/><path class="tool-red" d="M62 46h19l-2 19H64Z"/>${[66, 72, 78].map((x, i) => `<path class="tool-note tool-edge" style="--n:${i}" d="M${x} 42q-3-4 0-7t0-7"/>`).join("")}` },
    skim: { place: "pond", level: 1, at: [214, 234], art: `<g class="tool-stab"><circle class="tool-rock" cx="68" cy="52" r="5"/></g>${drops("tool-hop tool-rock", [[84, 66], [96, 64], [108, 62]])}` },
    flute: { place: "pond", level: 2, at: [214, 234], art: `<path class="tool-pole" d="M46 46 76 59"/>${[[80, 44], [90, 52], [98, 40]].map(([x, y], i) => `<g class="tool-note" style="--n:${i}"><path class="tool-line" d="M${x + 3} ${y}v-13q6 1 6 6"/><ellipse class="tool-flower" cx="${x}" cy="${y}" rx="4" ry="3"/></g>`).join("")}` },
    toyboat: { place: "pond", level: 3, at: [214, 234], art: `<path class="tool-line" d="M64 54Q76 72 92 66"/><g class="tool-blade" style="transform-origin:102px 72px;animation-duration:1s"><path class="tool-cream" d="M102 62V42q14 8 13 20Z"/><path class="tool-red" d="M88 64h30q-3 11-10 11H98q-8 0-10-11Z"/></g>` },
    fish: { place: "pond", level: 4, at: [279, 246], art: `<g class="tool-stab"><path class="tool-pole" d="M60 58 88 12"/><path class="tool-line" d="M88 12V42" style="stroke-width:1.2"/><circle class="tool-red" cx="88" cy="42" r="4"/></g>${drops("tool-puff tool-cream", [[88, 46]])}` },
    rope: { place: "harbour", level: 1, at: [134, 272], art: `<g class="tool-tug"><path class="tool-pole" d="M62 54Q78 66 98 58"/></g><ellipse class="tool-pole" cx="74" cy="78" rx="11" ry="4"/><ellipse class="tool-pole" cx="74" cy="73" rx="9" ry="3"/>` },
    net: { place: "harbour", level: 2, at: [134, 306], art: `<g class="tool-tilt"><path class="tool-pole" d="M58 50 88 68"/><path class="tool-cream" d="M84 66q10-8 20 2-2 16-12 16-9-4-8-18Z"/><path class="tool-edge" d="M84 66q10-8 20 2"/></g>${drops("tool-hop tool-sea", [[90, 84], [102, 84]])}` },
    flag: { place: "harbour", level: 3, at: [192, 300], art: `<g class="tool-tilt"><path class="tool-pole" d="M64 58V14"/><path class="tool-red" d="M66 14q10-5 18 0t16 0v19q-8 5-16 0t-18 0Z"/></g>` },
    signal: { place: "harbour", level: 4, at: [192, 300], art: `<path class="tool-edge" d="M64 52h14v5"/><circle class="tool-puff tool-gold" style="--n:0" cx="78" cy="66" r="9"/><path class="tool-trunk" d="M70 57h16v4H70ZM70 74h16v4H70Z"/><rect class="tool-gold" x="72" y="61" width="12" height="13"/>` },
  };

  /* Choose what the fox does in the valley, from the levels of `places`: half of
   * the time at the place of the last quest. Null when nothing is built. */
  function drawPlay(places, { last, before } = {}, random = Math.random) {
    const level = Object.fromEntries(places.map((place) => [place.key, place.level]));
    const open = Object.keys(PLAY).filter((name) => name !== before && PLAY[name].level <= (level[PLAY[name].place] ?? 0));
    const near = open.filter((name) => PLAY[name].place === last);
    const from = near.length && random() < 0.5 ? near : open;
    return from[Math.floor(random() * from.length)] ?? null;
  }

  /* Draw one task from `left`; an empty `left` starts a new round without
   * `last`. So every task comes before a repeat, and never twice in a row. */
  function drawTask({ left = [], last = null } = {}, random = Math.random) {
    const from = left.length ? left : Object.keys(TENDING).filter((task) => task !== last);
    const task = from[Math.floor(random() * from.length)];
    return { last: task, left: from.filter((other) => other !== task) };
  }

  /* Where the fox stands for a plant at x: on the side of `middle`, or where
   * `side` says. `side` is the side of the fox that has the plant. */
  function standFor({ x, y, side: given }, middle, scale, gap = 0) {
    const side = given ?? (x < middle ? -1 : 1);
    return { x: x - side * (REACH + gap) * scale, y, scale, side };
  }

  /* True when the straight way from a to b goes through the box, and not only along its edge. */
  function crosses(a, b, { left, right, back, front }) {
    let [start, end] = [0, 1];
    for (const [from, to, low, high] of [[a.x, b.x, left, right], [a.y, b.y, back, front]]) {
      if (from === to) {
        if (from <= low || from >= high) return false;
        continue;
      }
      const [one, two] = [(low - from) / (to - from), (high - from) / (to - from)];
      start = Math.max(start, Math.min(one, two));
      end = Math.min(end, Math.max(one, two));
    }
    return end - start > 1e-9;
  }

  /** The points from `from` to `to` on the shortest way around `box`, a thing on
   * the ground that the feet cannot go through. The last point is `to`. */
  function wayAround(from, to, box) {
    if (!box || !crosses(from, to, box)) return [to];
    const corners = [[box.left, box.back], [box.right, box.back], [box.right, box.front], [box.left, box.front]].map(([x, y]) => ({ x, y }));
    const ways = corners.flatMap((corner, i) => [[corner], [corner, corners[(i + 1) % 4]], [corner, corners[(i + 3) % 4]]]).map((way) => [...way, to]);
    const legs = (way) => way.map((point, i) => [way[i - 1] ?? from, point]);
    const length = (way) => legs(way).reduce((sum, [a, b]) => sum + Math.hypot(b.x - a.x, b.y - a.y), 0);
    const open = ways.filter((way) => legs(way).every(([a, b]) => !crosses(a, b, box)));
    return open.sort((a, b) => length(a) - length(b))[0] ?? [to]; // [to]: it is in the box
  }

  /* One speed on all the legs of a way: slow only at the start and at the end. */
  const EASE = { only: "ease-in-out", first: "cubic-bezier(0.4, 0, 0.6, 0.6)", middle: "linear", last: "cubic-bezier(0.4, 0.4, 0.6, 1)" };
  const easeOf = (i, count) => EASE[count === 1 ? "only" : i === 0 ? "first" : i === count - 1 ? "last" : "middle"];

  /* The paw goes over the thing, so the fox holds it. In a pose of its own, the
   * hands of the fox are at other places. */
  const PAW = '<circle class="fox-paw" cx="64.5" cy="54" r="4.6"/>';
  const held = ({ art = "", pose }) => (art && !pose ? art + PAW : art);

  const still = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
  const place = ({ x, y, scale }) => `translate(${x - 32 * scale}px, ${y - FEET * scale}px) scale(${scale})`;

  /* One fox. `el` is a .fox-walker; its transform attribute is its home.
   * `scaleAt(y)` makes it smaller at the back of a scene, `speed` is in units
   * of the scene per second, `onMove(from, to)` can change the layer, and the
   * fox walks around the box `around`. */
  function createGardener(el, { middle, speed, scaleAt, onMove, around }) {
    const { a, e, f } = el.transform.baseVal.consolidate().matrix;
    let at = { x: e + 32 * a, y: f + FEET * a, scale: a };
    const home = at;
    const tool = el.querySelector(".fox-tool");
    let turn = 0; // a new task ends the one before it
    let mood = el.dataset.pose;
    let walk = null;

    function rest() {
      tool.replaceChildren();
      delete el.dataset.task;
      delete el.dataset.walking;
      delete el.dataset.move;
      delete el.dataset.face;
      if (mood) el.dataset.pose = mood;
      else delete el.dataset.pose;
    }

    async function walkTo(to, hurry) {
      const now = new DOMMatrix(getComputedStyle(el).transform);
      let from = walk ? { x: now.e + 32 * now.a, y: now.f + FEET * now.a, scale: now.a } : at;
      walk?.cancel();
      delete el.dataset.pose;
      el.dataset.walking = "";
      at = to;
      const way = wayAround(from, to, around);
      for (const [i, point] of way.entries()) {
        const next = { scale: scaleAt(point.y), ...point };
        onMove?.(from, next);
        const duration = (Math.hypot(next.x - from.x, next.y - from.y) / (speed * (hurry ? 2.2 : 1))) * 1000;
        el.style.transform = place(next);
        const mine = el.animate([{ transform: place(from) }, { transform: place(next) }], { duration, easing: easeOf(i, way.length) });
        walk = mine;
        await mine.finished.catch(() => {}); // cancelled by the next task
        if (walk !== mine) return;
        from = next;
      }
      walk = null;
      onMove?.(to, to);
    }

    return {
      get busy() { return "task" in el.dataset || "walking" in el.dataset; },
      setMood(pose) {
        mood = pose;
        if (!this.busy) rest();
      },
      /* Leave the task and walk back to the first place. */
      async goHome() {
        turn += 1;
        const mine = turn;
        rest();
        if (at !== home) await walkTo(home, true);
        if (mine === turn) rest();
      },
      /* Be at the plant at `spot` without a walk, for reduced motion. */
      stand(spot) {
        turn += 1;
        walk?.cancel();
        walk = null;
        rest();
        at = standFor(spot, middle, scaleAt(spot.y));
        el.style.transform = place(at);
      },
      /* Walk to the plant at `spot` and do `task` or a moment. `onStart` runs when
       * the fox is there. False when a newer task ended this one. */
      async tend(spot, task, hurry = false, onStart = null) {
        turn += 1;
        const mine = turn;
        rest();
        const moment = MOMENTS[task];
        const stand = standFor(spot, middle, scaleAt(spot.y), moment && (spot.gap ?? GAP[about(moment)]));
        await walkTo(stand, hurry);
        if (mine !== turn) return false;
        rest();
        const job = moment ?? TENDING[task] ?? PLAY[task];
        const { ground = "", pose, move, face } = job;
        el.dataset.pose = pose ?? (stand.side > 0 ? "right" : "left");
        el.dataset.task = task;
        if (move) el.dataset.move = move;
        if (face) el.dataset.face = face;
        el.style.setProperty("--side", stand.side);
        const turned = (part) => `<g${stand.side > 0 ? "" : ' transform="translate(64 0) scale(-1 1)"'}>${part}</g>`;
        tool.innerHTML = `${turned(ground)}<g class="fox-held">${turned(held(job))}</g>`;
        onStart?.();
        await still(moment ? MOMENT_MS : TEND_MS);
        if (mine !== turn) return false;
        rest();
        return true;
      },
    };
  }

  const api = { TENDING, PLAY, drawTask, drawPlay, standFor, wayAround, held, createGardener };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else globalThis.Gardener = api;
})();
