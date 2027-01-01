/* The sky of the day — node:test (stdlib). */
import { test } from "node:test";
import assert from "node:assert/strict";
import { createRequire } from "node:module";

const { sunTimes, skyAt } = createRequire(import.meta.url)("../../static/sky.js");
const London = { lat: 51.5, lon: -0.1 };
const MIN = 60_000;

/* Sunrise and sunset as minutes after midnight UTC. */
const sun = (day, place) => {
  const noon = Date.parse(`${day}T12:00Z`);
  const { fromNoon, half } = sunTimes(noon, place);
  return [720 - fromNoon - half, 720 - fromNoon + half];
};
const near = (got, want) => got.forEach((value, i) => assert.ok(Math.abs(value - want[i]) <= 4, `${got} is not near ${want}`));

test("sunrise and sunset agree with published times", () => {
  near(sun("2027-01-01", London), [8 * 60 + 5, 16 * 60 + 1]);
  near(sun("2027-06-21", London), [3 * 60 + 43, 20 * 60 + 21]);
  near(sun("2027-03-20", { lat: 0, lon: 0 }), [6 * 60 + 4, 18 * 60 + 11]);
});

test("a winter day goes through each stage in order", () => {
  const seen = [];
  for (let at = Date.parse("2027-01-01T00:00Z"); at < Date.parse("2027-01-02T00:00Z"); at += 5 * MIN) {
    const { from } = skyAt(at, London);
    if (seen.at(-1) !== from) seen.push(from);
  }
  assert.deepEqual(seen, ["night", "dusk", "dawn", "morning", "midday", "afternoon", "sunset", "dusk", "night"]);
});

test("the sky never jumps, in any season or place", () => {
  for (const place of [London, { lat: 78, lon: 15 }, { lat: -33.9, lon: 151.2 }, { lat: 0, lon: 179.9 }]) {
    for (const day of ["2027-01-01", "2027-06-21", "2027-09-23"]) {
      const start = Date.parse(`${day}T00:00Z`);
      let before = skyAt(start, place);
      for (let m = 1; m <= 1440; m += 1) {
        const sky = skyAt(start + m * MIN, place);
        assert.ok(sky.mix >= 0 && sky.mix <= 1, `${day} ${m}`);
        assert.ok(Math.abs(sky.dark - before.dark) < 0.03 && Math.abs(sky.night - before.night) < 0.03, `${day} ${m}`);
        before = sky;
      }
    }
  }
});

test("the sun is high at noon and gone at night", () => {
  const noon = skyAt(Date.parse("2027-01-01T12:04Z"), London);
  assert.ok(noon.sunUp && noon.sunH > 0.99 && Math.abs(noon.sunX) < 0.05);
  const night = skyAt(Date.parse("2027-01-01T22:00Z"), London);
  assert.ok(!night.sunUp && night.dark === 1 && night.night === 1);
});

test("each weather of the server has a look, and only some have drops", () => {
  const { LOOKS, weatherLook, weatherArt } = createRequire(import.meta.url)("../../static/sky.js");
  const box = [0, 0, 240, 150];
  assert.deepEqual(Object.keys(LOOKS).sort(), ["clear", "cloudy", "fog", "partly", "rain", "snow", "thunder"]);
  assert.equal(weatherLook("frogs"), LOOKS.clear);
  for (const sky of ["clear", "partly", "cloudy", ""]) assert.equal(weatherArt(sky, box, 0.4), "");
  for (const sky of ["rain", "snow", "fog", "thunder"]) {
    const art = weatherArt(sky, box, 0.4);
    assert.match(art, new RegExp(`weather-${sky === "thunder" ? "bolt" : sky}`));
    assert.doesNotMatch(art, /NaN|undefined/);
  }
});
