/* What the fox does because of the weather, the time and the island — node:test (stdlib). */
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import moments from "../../static/moments.js";
import gardener from "../../static/gardener.js";
import sky from "../../static/sky.js";
import places from "../../static/places.js";

const { MOMENTS, WINDY_KMH, fits, about, drawMoment } = moments;
const read = (name) => readFileSync(new URL(`../../static/${name}`, import.meta.url), "utf8");
const [css, html] = [read("style.css"), read("index.html")];
const rows = Object.entries(MOMENTS);
const TIMES = ["dawn", "morning", "midday", "afternoon", "sunset", "dusk", "night"];
const WEATHERS = ["", ...Object.keys(sky.LOOKS)];
const now = (change = {}) => ({ weather: "", wind: 0, time: "midday", targets: [], ...change });

test("the fox has many moments, and no name is used two times", () => {
  assert.ok(rows.length >= 100);
  for (const [name] of rows) assert.ok(!(name in gardener.TENDING) && !(name in gardener.PLAY), name);
});

test("each moment has something to see, in styles that exist", () => {
  for (const [name, { art = "", ground = "", pose, move, face }] of rows) {
    assert.ok(art || ground || move || pose, name);
    assert.doesNotMatch(art + ground, /undefined|NaN/, name);
    for (const cls of [...(art + ground).matchAll(/class="([^"]+)"/g)].flatMap(([, list]) => list.split(" "))) assert.match(css, new RegExp(`\\.${cls}[ ,{:)]`), `${name} ${cls}`);
    for (const [kind, value] of Object.entries({ pose, move, face })) if (value) assert.ok(css.includes(`[data-${kind}="${value}"]`), `${name} ${value}`);
  }
});

test("each plant, thing and animal has a moment", () => {
  const targets = (kind) => rows.filter(([, { target }]) => target?.startsWith(`${kind}:`)).map(([, { target }]) => target.split(":")[1]).sort();
  const symbols = (kind) => [...html.matchAll(new RegExp(`<symbol id="${kind}-([^"]+)"`, "g"))].map(([, key]) => key).sort();
  assert.deepEqual(targets("thing"), symbols("thing"));
  assert.deepEqual(targets("animal"), symbols("animal"));
  const defs = html.slice(html.indexOf('id="island-plant-defs"'));
  assert.deepEqual(targets("plant"), [...new Set([...defs.matchAll(/data-plant-key="([^"]+)"/g)].map(([, key]) => key))].sort());
  for (const key of Object.keys(places.THING_STANDS)) assert.ok(targets("thing").includes(key), key);
});

test("each moment can happen, and each weather and time has one", () => {
  const all = WEATHERS.flatMap((weather) => TIMES.flatMap((time) => [0, WINDY_KMH].map((wind) => now({ weather, time, wind }))));
  for (const [name, moment] of rows) {
    const targets = moment.target ? [moment.target] : [];
    assert.ok(all.some((one) => fits(moment, { ...one, targets })), name);
  }
  for (const weather of WEATHERS.filter(Boolean)) assert.ok(rows.some(([, m]) => m.weather?.includes(weather)), weather);
  for (const time of TIMES) assert.ok(rows.some(([, m]) => m.time?.includes(time)), time);
});

test("a moment fits the weather, the time, the wind and the island", () => {
  assert.ok(fits(MOMENTS.umbrella, now({ weather: "rain" })) && !fits(MOMENTS.umbrella, now({ weather: "clear" })) && !fits(MOMENTS.umbrella, now()));
  assert.ok(fits(MOMENTS.countstars, now({ time: "night" })) && !fits(MOMENTS.countstars, now({ time: "night", weather: "cloudy" })));
  assert.ok(fits(MOMENTS.pinwheel, now({ wind: WINDY_KMH })) && !fits(MOMENTS.pinwheel, now()));
  assert.ok(fits(MOMENTS.frogleap, now({ targets: ["animal:frog"] })) && !fits(MOMENTS.frogleap, now({ targets: ["animal:duck"] })));
});

test("each moment of a subject comes before a repeat, and never two times in a row", () => {
  for (const random of [() => 0, () => 0.999, Math.random]) {
    let round = {};
    const drawn = [];
    for (let i = 0; i < 60; i += 1) {
      round = drawMoment(now({ weather: "rain" }), round, random);
      assert.ok(fits(MOMENTS[round.last], now({ weather: "rain" })));
      assert.notEqual(round.last, drawn.at(-1));
      drawn.push(round.last);
    }
    const wet = drawn.filter((name) => about(MOMENTS[name]) === "weather");
    const count = rows.filter(([, m]) => about(m) === "weather" && fits(m, now({ weather: "rain" }))).length;
    if (wet.length >= count) assert.equal(new Set(wet.slice(0, count)).size, count);
  }
});

test("one animal has the same chance as all the plants", () => {
  const targets = [...rows.filter(([, m]) => about(m) === "plant").map(([, m]) => m.target), "animal:frog"];
  let frogs = 0;
  for (let i = 0; i < 2000; i += 1) frogs += drawMoment(now({ targets }), {}).last === "frogleap";
  assert.ok(frogs > 350 && frogs < 650, String(frogs)); // one of four subjects
});

test("the time of the day is a word, and the morning twilight is the dawn", () => {
  const London = { lat: 51.5, lon: -0.1 };
  const at = (hour) => sky.timeOf(sky.skyAt(Date.parse(`2027-01-01T${hour}Z`), London));
  assert.deepEqual(["03:00", "07:40", "12:00", "16:30", "22:00"].map(at), ["night", "dawn", "midday", "dusk", "night"]);
});
