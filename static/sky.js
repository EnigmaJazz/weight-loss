/* The sky of the day: where the sun is, the two stages that the colours are
 * between, and the weather. No DOM and no network; app.js puts the result on the scenes, and
 * style.css has the colours (--sky-<stage>-*). */
(() => {
  "use strict";

  const MIN = 60_000;
  const DAY = 1440;
  const RAD = Math.PI / 180;
  /* The middle of England, for a user who gave no place. */
  const HOME = { lat: 52.5, lon: -1.9 };

  /** Minutes from the nearest solar noon (-720 to 720), and half of the length
   * of the day in minutes, at a place. Good to a few minutes. */
  function sunTimes(now, { lat, lon } = HOME) {
    const date = new Date(now);
    const day = (now - Date.UTC(date.getUTCFullYear(), 0, 1)) / (DAY * MIN);
    const year = (2 * Math.PI * day) / 365.25;
    const slow = 229.18 * (0.000075 + 0.001868 * Math.cos(year) - 0.032077 * Math.sin(year) - 0.014615 * Math.cos(2 * year) - 0.040849 * Math.sin(2 * year));
    const tilt = 0.006918 - 0.399912 * Math.cos(year) + 0.070257 * Math.sin(year) - 0.006758 * Math.cos(2 * year) + 0.000907 * Math.sin(2 * year) - 0.002697 * Math.cos(3 * year) + 0.00148 * Math.sin(3 * year);
    const noon = DAY / 2 - 4 * lon - slow; // minutes after midnight UTC
    const minute = (now / MIN) % DAY;
    const fromNoon = ((((minute - noon + DAY / 2) % DAY) + DAY) % DAY) - DAY / 2;
    const cos = (Math.sin(-0.833 * RAD) - Math.sin(lat * RAD) * Math.sin(tilt)) / (Math.cos(lat * RAD) * Math.cos(tilt));
    const half = (Math.acos(Math.min(1, Math.max(-1, cos))) / RAD) * 4;
    return { fromNoon, half };
  }

  /* [stage, minutes from noon, how dark the land is, how clear the stars are] */
  const stages = (half) => [
    ["night", -DAY / 2, 1, 1],
    ["night", -half - 85, 1, 1],
    ["dusk", -half - 35, 0.6, 0.3],
    ["dawn", -half + 10, 0.2, 0],
    ["morning", -half + 100, 0, 0],
    ["midday", 0, 0, 0],
    ["afternoon", half - 110, 0, 0],
    ["sunset", half - 10, 0.15, 0],
    ["dusk", half + 30, 0.6, 0.3],
    ["night", half + 80, 1, 1],
    ["night", DAY / 2, 1, 1],
  ];

  /** The sky at a moment: `from` and `to` are stages and `mix` (0 to 1) is the
   * way between them, `dark` is the land, `night` the stars. The sun goes from
   * `sunX` -1 to 1, and `sunH` is its height, 0 at the horizon and 1 at noon. */
  function skyAt(now, place) {
    const { fromNoon, half: real } = sunTimes(now, place);
    const half = Math.min(610, Math.max(150, real)); // in the far north too, each day has each stage
    const list = stages(half);
    const next = Math.max(1, list.findIndex(([, at]) => at >= fromNoon));
    const [a, b] = [list[next - 1], list[next]];
    const mix = (fromNoon - a[1]) / (b[1] - a[1]);
    const between = (i) => a[i] + (b[i] - a[i]) * mix;
    const sunX = fromNoon / half;
    return { from: a[0], to: b[0], mix, dark: between(2), night: between(3), sunX, sunH: Math.cos((sunX * Math.PI) / 2), sunUp: Math.abs(sunX) < 1.08 };
  }

  /** The time of the day at a sky, as a word. The first half of the day has "dawn" for "dusk". */
  function timeOf({ from, to, mix, sunX }) {
    const stage = mix < 0.5 ? from : to;
    return stage === "dusk" && sunX < 0 ? "dawn" : stage;
  }

  const NIGHT = { from: "night", to: "night", mix: 0, dark: 1, night: 1, sunX: 0, sunH: -0.4, sunUp: false };

  /* ---- the weather -------------------------------------------------------- */

  /* How grey the sky is, and how much of the sun, the moon and the stars shows. */
  const LOOKS = {
    clear: { grey: 0, clear: 1 },
    partly: { grey: 0.1, clear: 0.9 },
    cloudy: { grey: 0.5, clear: 0.25 },
    fog: { grey: 0.65, clear: 0.15 },
    rain: { grey: 0.65, clear: 0 },
    snow: { grey: 0.5, clear: 0 },
    thunder: { grey: 0.85, clear: 0 },
  };
  const weatherLook = (sky) => LOOKS[sky] ?? LOOKS.clear;

  /* Spread `count` points over a box with no random numbers, so a new drawing
   * has each point at the same place. */
  const spread = (count, [x, y, w, h]) => Array.from({ length: count }, (_, i) => [
    Math.round(x + ((i * 0.61803) % 1) * w),
    Math.round(y + ((i * 0.75488 + 0.3) % 1) * h),
  ]);

  /** What falls or floats in front of a scene, as SVG. `box` is [x, y, width,
   * height] in the units of the scene and `size` is 1 for the largest scene. */
  function weatherArt(sky, box, size) {
    const [x, y, w, h] = box;
    const count = Math.round(w / (size * 7));
    const layers = (cls, draw) => [0, 1, 2].map((n) => `<g class="${cls}" style="--n:${n};--fall:${Math.round(40 * size)}px">${draw(spread(count, box).filter((_, i) => i % 3 === n))}</g>`).join("");
    const rain = () => layers("weather-rain", (list) => `<path style="stroke-width:${2 * size}" d="${list.map(([a, b]) => `M${a} ${b}l${-3 * size} ${14 * size}`).join("")}"/>`);
    if (sky === "rain") return rain();
    if (sky === "thunder") {
      const bolt = `M${x + w * 0.3} ${y + h * 0.06}l${-14 * size} ${34 * size}h${14 * size}l${-8 * size} ${30 * size} ${28 * size} ${-40 * size}h${-14 * size}l${12 * size} ${-24 * size}Z`;
      return `<path class="weather-bolt" d="${bolt}"/>${rain()}`;
    }
    if (sky === "snow") return layers("weather-snow", (list) => list.map(([a, b], i) => `<circle cx="${a}" cy="${b}" r="${(i % 3 ? 2 : 3) * size}"/>`).join(""));
    if (sky === "fog") return [0.18, 0.34, 0.52, 0.7].map((at, n) => `<rect class="weather-fog" style="--n:${n}" x="${Math.round(x - w * 0.1 + (n % 2) * w * 0.15)}" y="${Math.round(y + h * at)}" width="${Math.round(w * 1.05)}" height="${Math.round(h * 0.1)}" rx="${Math.round(h * 0.05)}"/>`).join("");
    return "";
  }

  const api = { HOME, NIGHT, LOOKS, sunTimes, skyAt, timeOf, weatherLook, weatherArt };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else globalThis.Sky = api;
})();
