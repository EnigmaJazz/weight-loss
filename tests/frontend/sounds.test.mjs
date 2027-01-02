/* The sounds of the app — node:test (stdlib). */
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync, statSync } from "node:fs";
import { createRequire } from "node:module";

const { TONES, EFFECTS, CALLS, RECORDED, LAYERS, layersNow } = createRequire(import.meta.url)("../../static/sounds.js");
const between = (a, b) => (a + b) / 2;

/* An exponential ramp to 0 throws in the browser, and a loud note hurts. */
function checkNotes(name, notes) {
  assert.ok(notes.length, `${name} has no notes`);
  for (const { f, to = f, at, len, level } of notes) {
    assert.ok(f >= 50 && f < 20_000 && to >= 50 && to < 20_000, `${name}: a phone cannot play ${f} to ${to} Hz`);
    assert.ok(at >= 0 && len > 0 && level > 0 && level <= 1, `${name}: ${at} ${len} ${level}`);
  }
}

test("each animal of the valley has a call", () => {
  const source = readFileSync(new URL("../../valley.py", import.meta.url), "utf8");
  const animals = [...source.matchAll(/ValleyAnimal\("(\w+)"/g)].map(([, key]) => key);
  assert.equal(animals.length, 20);
  assert.deepEqual(Object.keys(CALLS).sort(), animals.sort());
  for (const [name, notes] of Object.entries(CALLS)) checkNotes(name, notes);
});

test("each effect is a short melody in each tone", () => {
  for (const [name, melody] of Object.entries(EFFECTS)) {
    for (const [half, at, len, level] of melody) {
      assert.ok(at + len <= 3, `${name} is too long`);
      for (const tone of Object.values(TONES)) checkNotes(name, tone(523 * 2 ** (half / 12), at, len, level));
    }
  }
});

test("each layer of the background has a recording, noise or notes", () => {
  for (const [name, { file, bed, now }] of Object.entries(LAYERS)) {
    assert.ok(file || bed || now, name);
    if (!now) continue;
    const { notes, wait } = now(between);
    checkNotes(name, notes);
    assert.ok(wait > 0, `${name} never waits`);
  }
});

test("each recording is a small file, and SOURCES.md says where it is from", () => {
  const folder = new URL("../../static/sounds/", import.meta.url);
  const sources = readFileSync(new URL("SOURCES.md", folder), "utf8");
  const layers = Object.values(LAYERS).flatMap(({ file }) => file ?? []);
  const calls = RECORDED.map((name) => `call-${name}`);
  for (const name of RECORDED) assert.ok(CALLS[name], `${name} has no notes for when its file does not load`);
  for (const file of [...layers, ...calls]) {
    assert.ok(statSync(new URL(`${file}.mp3`, folder)).size < 400_000, file);
    assert.ok(sources.includes(`| ${file}.mp3 |`), file);
  }
});

test("the background fits the time, the weather and the open place", () => {
  const island = { night: false, weather: "clear", windy: false, place: null };
  const layers = (change) => layersNow({ ...island, ...change });
  assert.deepEqual(layers({}), { birds: 1, harbour: 0.5 });
  assert.deepEqual(layers({ night: true, windy: true }), { crickets: 1, wind: 1, harbour: 0.5 });
  assert.deepEqual(layers({ weather: undefined, place: "garden" }), { birds: 1, garden: 1 });
  assert.deepEqual(layers({ weather: "thunder", place: "garden" }), { rain: 1, thunder: 1 }); // no bees in the rain
  assert.deepEqual(layers({ weather: "snow", windy: true, place: "harbour" }), { snow: 1, harbour: 1 });
  for (const weather of ["clear", "partly", "cloudy", "fog", "rain", "snow", "thunder"]) {
    for (const place of [null, "lookout", "garden", "cabin", "pond", "harbour"]) {
      for (const night of [true, false]) {
        for (const name of Object.keys(layers({ weather, place, night, windy: true }))) assert.ok(LAYERS[name], name);
      }
    }
  }
});
