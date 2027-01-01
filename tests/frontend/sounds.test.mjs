/* The sounds of the app — node:test (stdlib). */
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";

const { TONES, EFFECTS, CALLS, LAYERS } = createRequire(import.meta.url)("../../static/sounds.js");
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

test("each layer of the background has noise or notes, and waits between them", () => {
  for (const [name, { bed, now }] of Object.entries(LAYERS)) {
    assert.ok(bed || now, name);
    if (!now) continue;
    const { notes, wait } = now(between);
    checkNotes(name, notes);
    assert.ok(wait > 0, `${name} never waits`);
  }
});
