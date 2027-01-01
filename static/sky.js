/* The sky of the day: where the sun is, and the two stages that the colours are
 * between. No DOM and no network; app.js puts the result on the scenes, and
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

  const NIGHT = { from: "night", to: "night", mix: 0, dark: 1, night: 1, sunX: 2, sunH: 0, sunUp: false };

  const api = { HOME, NIGHT, sunTimes, skyAt };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else globalThis.Sky = api;
})();
