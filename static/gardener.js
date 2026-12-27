/* The fox as a gardener: it walks to a plant and does one garden task there.
 * Today and Island each have a fox; app.js decides where it goes and when.
 *
 * The art is in the units of #island-fox-full-symbol (64 x 82) and is drawn for
 * the right hand, which is at 64.5,54. The plant is REACH units from the middle
 * of the fox. For a plant on the left, the whole tool is mirrored. */
(() => {
  "use strict";

  const REACH = 58;
  const FEET = 79;
  const TEND_MS = 2600;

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
      art: `<g class="tool-tug"><path class="tool-edge" d="M78 80q-2 5-5 6M78 80v8M78 80q2 5 5 6"/><path class="tool-leaf" d="M78 80Q62 76 64 58 76 62 78 80Q78 60 90 58 92 74 78 80Z"/></g>${drops("tool-hop tool-trunk", [[72, 80], [85, 80]])}`,
    },
    sing: {
      say: "Plants like a song. La, la, la!",
      pose: "cheer",
      art: [[72, 38], [84, 46], [94, 36]].map(([x, y], i) => `<g class="tool-note" style="--n:${i}"><path class="tool-line" d="M${x + 3} ${y}v-13q6 1 6 6"/><ellipse class="tool-flower" cx="${x}" cy="${y}" rx="4" ry="3"/></g>`).join(""),
    },
  };

  /* Draw one task from `left`; an empty `left` starts a new round without
   * `last`. So every task comes before a repeat, and never twice in a row. */
  function drawTask({ left = [], last = null } = {}, random = Math.random) {
    const from = left.length ? left : Object.keys(TENDING).filter((task) => task !== last);
    const task = from[Math.floor(random() * from.length)];
    return { last: task, left: from.filter((other) => other !== task) };
  }

  /* Where the fox stands for a plant at x: on the side of `middle`. */
  function standFor({ x, y }, middle, scale) {
    const side = x < middle ? -1 : 1; // the side of the fox that has the plant
    return { x: x - side * REACH * scale, y, scale, side };
  }

  const still = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
  const place = ({ x, y, scale }) => `translate(${x - 32 * scale}px, ${y - FEET * scale}px) scale(${scale})`;

  /* One fox. `el` is a .fox-walker; its transform attribute is its home.
   * `scaleAt(y)` makes it smaller at the back of a scene, `speed` is in units
   * of the scene per second, and `onMove(from, to)` can change the layer. */
  function createGardener(el, { middle, speed, scaleAt, onMove }) {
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
      if (mood) el.dataset.pose = mood;
      else delete el.dataset.pose;
    }

    async function walkTo(to, hurry) {
      const now = new DOMMatrix(getComputedStyle(el).transform);
      const from = walk ? { x: now.e + 32 * now.a, y: now.f + FEET * now.a, scale: now.a } : at;
      walk?.cancel();
      onMove?.(from, to);
      delete el.dataset.pose;
      el.dataset.walking = "";
      const duration = (Math.hypot(to.x - from.x, to.y - from.y) / (speed * (hurry ? 2.2 : 1))) * 1000;
      el.style.transform = place(to);
      at = to;
      const mine = el.animate([{ transform: place(from) }, { transform: place(to) }], { duration, easing: "ease-in-out" });
      walk = mine;
      await mine.finished.catch(() => {}); // cancelled by the next task
      if (walk !== mine) return;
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
        rest();
        at = standFor(spot, middle, scaleAt(spot.y));
        el.style.transform = place(at);
      },
      /* Walk to the plant at `spot` and do `task`. False when a newer task ended this one. */
      async tend(spot, task, hurry = false) {
        turn += 1;
        const mine = turn;
        rest();
        const stand = standFor(spot, middle, scaleAt(spot.y));
        await walkTo(stand, hurry);
        if (mine !== turn) return false;
        rest();
        const { art, pose } = TENDING[task];
        el.dataset.pose = pose ?? (stand.side > 0 ? "right" : "left");
        el.dataset.task = task;
        tool.innerHTML = `<g${stand.side > 0 ? "" : ' transform="translate(64 0) scale(-1 1)"'}>${art}</g>`;
        await still(TEND_MS);
        if (mine !== turn) return false;
        rest();
        return true;
      },
    };
  }

  const api = { TENDING, drawTask, standFor, createGardener };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else globalThis.Gardener = api;
})();
